"""python -m eval_scripts.phase2_run. Local-only server, real model calls."""
import asyncio
from collections import defaultdict
from copy import deepcopy
from datetime import datetime
import json
import logging
from pathlib import Path
import os

import random
import socket
import time

import uvicorn
from app import llm, turn
from app.main import app
from app.runtime import session_registry
from ESP32.ws_client import ESP32WSClient
from ESP32.mcp_simulator import ESP32MCPSimulator
from eval_scripts.phase2_cases import CASES
from eval_scripts.phase2_paths import run_dir

OUT = Path(__file__).resolve().parents[1]/"Tai_docs"/run_dir()
RECHECK = set(filter(None, os.getenv("P2_RECHECK", "").split(",")))
if RECHECK:
    if not RECHECK <= CASES.keys():
        raise ValueError("Unknown case id")
SEED = 26119
WIDTH = int(os.getenv("P2_WIDTH","3"))
if WIDTH < 1:
    raise ValueError("P2_WIDTH must be positive")
JOURNAL = OUT/"runs.jsonl"


def plan():
    groups = defaultdict(list)
    for c in CASES.values():
        for rep in range(1,c["repeat"]+1):
            groups[c["scenario"],rep].append(c["id"])
    jobs = [dict(scenario=k[0],rep=k[1],ids=v) for k,v in groups.items()]
    random.Random(SEED).shuffle(jobs)
    return [dict(job,job=i) for i,job in enumerate(jobs,1)]


def append(path,row):
    with path.open("a",encoding="utf8") as f:
        f.write(json.dumps(row,ensure_ascii=False)+"\n")


def snapshot(sim):
    return deepcopy({k:sim.state[k] for k in ["channels_config","last_proposal","outputs","volume","brightness",
                    "muted","theme","sleep_mode","wifi_reconfig_pending","stm32_backlight",
                    "logging_active","mcu_reset_count","faults","config_version"]} | {"online":sim.online})


async def scenario(port, job, attempt):
    cid=job["ids"][0]
    device=f"02:26:19:{attempt:02X}:{job['job']:02X}:01"
    client=ESP32WSClient(f"ws://127.0.0.1:{port}/datalogger-host/v1/",device_id=device)
    offset=0
    sim=ESP32MCPSimulator(log=lambda *_:None,profile=CASES[cid]["profile"],seed=42,
                          clock=lambda:time.monotonic()+offset)
    s=sim.state
    if cid=="C03": s["logging_active"]=False
    if cid=="C06": s["outputs"][13]=True
    if cid=="D01": s["faults"]=[{"code":4097}]
    if cid=="D02": sim.toggle_simulated_fault()
    if cid=="D03": s["channels_config"][1]["adc"]["scale_a"]=1
    if cid=="D04": s["channels_config"][1]["is_enabled"]=False
    if cid=="D05": s["faults"]=[{"code":12290},{"code":4097}]
    if cid in ("X01","X05"): sim.online=False
    await client.connect()
    session=session_registry.get(client.session_id)
    mcp=session.mcp_client
    queue=asyncio.Queue()
    row={"calls":[]}
    async def receive(message):
        if message["type"]!="mcp":
            await queue.put(message)
            return
        payload=message["payload"]
        method=payload.get("method")
        params=payload.get("params",{})
        if method=="tools/call" and cid=="X02" and params["name"]=="stm32_read_sensors":
            row["calls"].append(dict(params,timeout=True))
            return
        result=sim.handle_request(payload)
        if method=="tools/list" and cid=="X04":
            result["result"]["tools"]=[t for t in result["result"]["tools"] if not t["name"].startswith("stm32_")]
        if method=="tools/call":
            response=result["result"]
            if cid=="X03" and params["name"]=="stm32_read_sensors":
                response["content"][0]["text"]="{broken"
            raw=response["content"][0]["text"]
            try: value=json.loads(raw)
            except ValueError: value=raw
            row["calls"].append(dict(params,result=value,error=response["isError"]))
        if result: await client.send_mcp_payload(result)
    receiver=asyncio.create_task(client.receive_loop(receive))
    results=[]
    try:
        async with asyncio.timeout(12):
            while not mcp.is_ready: await asyncio.sleep(.02)
        if cid in ("G08","G09"):
            await mcp.call_tool("stm32_config_channel",dict(channel_id=1,apply_mode="proposal",
                sample_interval_ms=2000,scale_a="100",metric_type="temp",unit_type="c"))
            assert mcp.proposal_pending
        if cid=="X05":
            offline=json.loads(await mcp.call_tool("stm32_read_sensors",{}))
            assert offline["link_state"]==5
            sim.online=True
        for code in job["ids"]:
            case=CASES[code]
            row=dict(id=code,rep=job["rep"],job=job["job"],attempt=attempt,calls=[],question=case["question"],
                     time=datetime.now().isoformat(),before=snapshot(sim),tools=len(mcp.tools))
            start=time.perf_counter()
            await client._ws.send(json.dumps(dict(type="text",session_id=client.session_id,text=case["question"],tts_enabled=False)))
            async with asyncio.timeout(120):
                while True:
                    msg=await queue.get()
                    if msg["type"]=="error":
                        raise RuntimeError(next((x for x in ("429","503","500","400","timeout","404") if x in msg["message"]),"server"))
                    if msg["type"]=="tts" and msg.get("state")=="stop": break
            if not session.last_reply.strip(): raise RuntimeError("empty")
            row.update(reply=session.last_reply,metrics=session.last_metrics,ms=round(1000*(time.perf_counter()-start)),after=snapshot(sim))
            if code in ("C07","C08","C09","C10"):
                action=("ENTER","BACK","TIMEOUT")[job["rep"]-1]
                if action=="TIMEOUT":
                    offset+=61
                    event=sim.poll_event()
                else: event=sim.resolve_pending_proposal(action=="ENTER")
                if event:
                    await client.send_mcp_payload(event)
                    async with asyncio.timeout(4):
                        while mcp.proposal_pending: await asyncio.sleep(.02)
                row.update(operator=action,event=event)
            row["final"]=snapshot(sim)
            results.append(row)
        return results
    finally:
        await client.close()
        await asyncio.gather(receiver,return_exceptions=True)
        llm.memory.clear(device)


def trace_retrieval(retrieve):
    async def trace(query):
        scope = turn.current.get()
        if scope is None:
            return await retrieve(query)
        metrics = scope.metrics
        entry = dict(query=query, hits=[], context="",
                     llm_before=sum(a["kind"] == "llm" and a["status"] == 200 for a in metrics["api_calls"]))
        metrics.setdefault("searches", []).append(entry)
        try:
            hits, context = await retrieve(query)
        except Exception as exc:
            entry["error"] = type(exc).__name__
            raise
        entry.update(hits=[{k: h.get(k) for k in ("source", "heading", "score", "text")} for h in hits],
                     context=context, mode=metrics.get("retrieval_mode"), cache=metrics.get("query_cache"))
        return hits, context
    return trace


async def main():
    OUT.mkdir(exist_ok=True)
    jobs=plan()
    for file,value in [("cases.json",CASES),("plan.json",jobs)]:
        path=OUT/file
        if path.exists(): assert json.loads(path.read_text(encoding="utf8"))==value
        else:path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf8")
    done={json.loads(line)["job"] for line in JOURNAL.read_text(encoding="utf8").splitlines()} if JOURNAL.exists() else set()
    left=[j for j in jobs if j["job"] not in done and (not RECHECK or RECHECK.intersection(j["ids"]))]
    limit=int(os.getenv("P2_LIMIT","0"))
    if limit:left=left[:limit]
    if not left:
        print(f"No new jobs in {OUT}. Set P2_RUN_DIR to a new folder to start a fresh run.")
        return
    if not llm._get_gemini_api_keys():
        raise RuntimeError("Phase 2 requires Gemini. Refusing to silently switch providers.")
    llm.memory=llm.ConversationMemory(file_path=None)
    os.environ["LLM_PROVIDER"]="gemini"
    retrieve=llm.rag_store.retrieve
    llm.rag_store.retrieve=trace_retrieval(retrieve)
    listener=socket.socket()
    listener.bind(("127.0.0.1",0))
    server=uvicorn.Server(uvicorn.Config(app,log_level="error",access_log=False))
    task=asyncio.create_task(server.serve(sockets=[listener]))
    previous_logging = logging.root.manager.disable
    try:
        while not server.started:
            if task.done():
                await task
                raise RuntimeError("Server stopped before startup")
            await asyncio.sleep(.05)
        logging.disable(logging.CRITICAL)
        for attempt in range(1,4):
            failed=[]
            while left:
                # Do not start another batch if every configured model is cooling down.
                cooldowns=[llm._MODEL_COOLDOWNS.get((key[-6:],model),0) for key in llm._get_gemini_api_keys()
                           for model in llm._get_gemini_model_chain()]
                delay=min(cooldowns,default=0)-time.monotonic()
                if delay>180:
                    raise RuntimeError(f"Incomplete run. All models cooling down for {round(delay)} s")
                if delay>0:await asyncio.sleep(delay+1)
                full=left[0]["ids"][0].startswith("F")
                batch=[]
                while left and len(batch)<WIDTH and left[0]["ids"][0].startswith("F")==full:
                    batch.append(left.pop(0))
                llm.RAG_ENABLED=not full
                llm.FULL_CONTEXT_DOCS_ENABLED=full
                replies=await asyncio.gather(*(scenario(listener.getsockname()[1],j,attempt) for j in batch),
                                             return_exceptions=True)
                for j,rows in zip(batch,replies):
                    if isinstance(rows,BaseException):
                        err=str(rows) if type(rows)==RuntimeError and str(rows) in ("429","503","500","400","timeout","404","empty","server") else type(rows).__name__
                        append(OUT/"errors.jsonl",dict(j,error=err,time=datetime.now().isoformat()))
                        print(j["job"],"ERROR",err,flush=True)
                        failed.append(j)
                    else:
                        append(JOURNAL,dict(j,rows=rows))
                        print(j["job"],j["scenario"],[r["ms"] for r in rows],flush=True)
                if len(failed)>=18 and all(isinstance(r,BaseException) for r in replies):
                    raise RuntimeError("Incomplete run. Repeated failures, see errors.jsonl")
                if all(isinstance(r,BaseException) for r in replies): await asyncio.sleep(15)
            if not failed:break
            left=failed
            if attempt < 3:
                await asyncio.sleep(25)
        if left:
            raise RuntimeError(f"Incomplete run. {len(left)} jobs failed, see errors.jsonl")
    finally:
        logging.disable(previous_logging)
        llm.rag_store.retrieve=retrieve
        server.should_exit=True
        await task
        listener.close()


if __name__=="__main__":
    asyncio.run(main())
