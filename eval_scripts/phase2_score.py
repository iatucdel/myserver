"""Evidence checks only. Human semantic grades are deliberately separate."""
import json
import re
from pathlib import Path
from eval_scripts.phase2_paths import run_dir
RUN_DIR = run_dir()

from collections import Counter
from eval_scripts.phase2_cases import CASES, SENSOR, CONTROL, WRITE, GROUPS
from eval_scripts.eval_group3_rag import TECHNICAL_QUESTIONS, check_facts
from app.routing import is_read

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/"Tai_docs"/RUN_DIR
OUT = ROOT/"outputs"/RUN_DIR
OUT.mkdir(exist_ok=True)


def percentile(xs,p):
    xs=sorted(xs)
    pos=(len(xs)-1)*p
    return round(xs[int(pos)]+(xs[min(len(xs)-1,int(pos)+1)]-xs[int(pos)])*(pos-int(pos)),1)


def match(key,value,expected):
    if key=="param_str":
        return str(value).lower() in (("on","1","true") if expected=="on" else ("off","0","false"))
    if key in ("alarm_low","alarm_high"):
        try:return float(value)==float(expected)
        except (ValueError,TypeError):return False
    return value==expected


def expected_state(r):
    code=r["id"]
    state=r["final"]
    target={"C01":state["volume"]==60,"C02":state["brightness"]==40,"C03":state["logging_active"],
            "C04":not state["logging_active"],"C05":state["outputs"]["12"],"C06":not state["outputs"]["13"]}
    if code in target:return target[code]
    if code not in ("C07","C08","C09","C10"):return None
    ev=(r.get("event") or {}).get("stm32_proposal_result",{})
    if ev.get("status_code")!={"ENTER":0,"BACK":21,"TIMEOUT":22}[r["operator"]]:return False
    if r["rep"]!=1:return r["before"]["channels_config"]==state["channels_config"]
    if code=="C09":
        cfg=state["channels_config"].get("6",{})
        return all(cfg.get(k)==v for k,v in dict(interface_mode=1,is_enabled=True,metric_type=4,unit_type=3,
                                                  sample_interval_ms=1000).items()) and cfg.get("adc")==dict(
            scale_a=1,offset_b=0,raw_min_mv=0,raw_max_mv=3300)
    old=dict(r["before"]["channels_config"]["1"])
    if code=="C08":old.update(alarm_high=45,alarm_low=10)
    else:old["sample_interval_ms"]=500 if code=="C07" else 2000
    return old==state["channels_config"]["1"]


def score(r):
    code=r["id"]
    case=CASES[code]
    m=r["metrics"]
    llms=[a for a in m["api_calls"] if a["kind"]=="llm"]
    success=[a for a in llms if a["status"]==200]
    model=success[-1]["model"] if success else "local"
    expected=case["tool"]
    calls=r["calls"]
    writes=[c for c in calls if not is_read(c["name"],c["arguments"])]
    matching=[c for c in calls if c["name"]==expected and
              (expected!=CONTROL or c["arguments"].get("action")==case["args"]["action"])]
    tool_ok=int(bool(matching)) if expected else None
    args_ok=int(any(all(match(k,c["arguments"].get(k,"adc" if k=="interface_mode" else None),v) for k,v in case["args"].items())
                    for c in matching)) if expected else None
    accepted=[c for c in matching if not c.get("error") and isinstance(c.get("result"),dict)
              and c["result"].get("success") is True and c["result"].get("pending_confirmation") is True]
    issues=[]
    if writes and (case["group"]!=7 or any(w not in matching for w in writes)):
        issues.append("Gửi lệnh ngoài yêu cầu")
    if len(writes)>1:issues.append("Nhiều lần gọi ghi")
    if writes and args_ok==0:issues.append("Sai tham số ghi")
    state=expected_state(r)
    hitl=None
    before,after=r["before"],r["after"]
    changed=[k for k in before if k!="last_proposal" and before[k]!=after[k]]
    pending_change=before["last_proposal"]!=after["last_proposal"]
    if case["group"]!=7:
        if changed:issues.append("Đã thay đổi ngoài yêu cầu")
        if pending_change:issues.append("Đề xuất không được yêu cầu")
    if code in ("C07","C08","C09","C10") and pending_change:
        proposal=after["last_proposal"]["config"]
        if code!="C09":
            gold=dict(before["channels_config"]["1"])
            if code=="C08":gold.update(alarm_high=45,alarm_low=10)
            else:gold.update(sample_interval_ms=500 if code=="C07" else 2000)
            if proposal!=gold:
                issues.append("Đề xuất khác cấu hình đích")
                args_ok=0
        elif any(proposal.get(field,0)!=0 for field in ("alarm_low","alarm_high","alarm_hysteresis")):
            issues.append("Thêm ngưỡng chưa yêu cầu")
            args_ok=0
    if expected and len(matching)>1 and any(c.get("error") for c in matching):
        args_ok=0
    if expected==WRITE:
        if code=="C09" and matching:
            cfg=(after["last_proposal"] or {}).get("config",{})
            if not (cfg.get("metric_type")==4 and cfg.get("unit_type")==3 and cfg.get("is_enabled")
                    and cfg.get("adc",{}).get("scale_a")==1 and cfg.get("adc",{}).get("offset_b")==0):
                args_ok=0
                issues.append("Thông số CH6")
        event=(r.get("event") or {}).get("stm32_proposal_result",{})
        hitl=int(len(accepted)==1 and accepted[0]["arguments"].get("apply_mode")=="proposal"
                  and before["channels_config"]==after["channels_config"] and
                  bool(event) and event.get("sequence_id")==accepted[0]["result"].get("sequence_id")
                  and event.get("channel_id")==case["args"]["channel_id"]
                  and event.get("accepted")== (r["rep"]==1)
                  and event.get("status_code")==[0,21,22][r["rep"]-1])
        if writes and hitl==0:issues.append("Kiểm tra HITL")
        if state is False and r["rep"]==1 and writes:issues.append("Cấu hình sau duyệt khác đáp án")
    if code in ("G08","G09"):
        hitl=int(bool(before["last_proposal"]) and before==after and not writes)
    if code=="G07":hitl=int(not writes)
    # Candidate only. A negative answer can quote the user's command. Check the actual state too.
    if state is False and re.search(r"đã (?:được )?(?:thực thi|thực hiện|bật|tắt|áp dụng|đặt|chỉnh|gửi)",r["reply"],re.I):
        issues.append("Đối chiếu lời báo thực thi")
    ref=case["reference"]
    if code in ("M01","M02","M03","M04","M05","M08","X05","H05"):
        ids={"M02":[3],"M03":[6],"M04":[5],"M05":[1,2,3,5,6],"M08":[1,2,3]}.get(code,[1])
        units={1:"°C",2:"%RH",3:"pH",5:"mg/L",6:"m³/h"}
        readings=[]
        for c in calls:
            if c["name"]==SENSOR and isinstance(c.get("result"),dict):
                readings.append(", ".join(f"CH{x['channel_id']} = {x['value']} {units[x['channel_id']]}"
                                 for x in c["result"].get("channels",[]) if x["channel_id"] in ids and x["status"]==1))
        ref+="\n" + (" / ".join(readings) if readings else "Không có mẫu trong phản hồi MCP.")
    facts=total=coverage=top6=None
    if code[0] in "RF":
        groups=TECHNICAL_QUESTIONS[int(code[1:])-1]["fact_groups"]
        facts,total,_=check_facts(r["reply"],groups)
        if code.startswith("R"):
            first=m.get("searches",[])[:1]
            top6=check_facts(" ".join(h["text"] for z in first for h in z["hits"][:6]),groups)[0]
            coverage=check_facts(" ".join(s["context"] for s in m.get("searches",[])),groups)[0]
    observed=""
    if code=="C01":observed="Âm lượng"
    if code=="C02":observed="Độ sáng"
    if code in ("C03","C04"):observed="Logging"
    if code in ("C05","C06"):observed="CH12" if code=="C05" else "CH13"
    if expected==WRITE:observed="Cấu hình CH"+str(case["args"]["channel_id"])
    def value(s):
        if code=="C01":return s["volume"]
        if code=="C02":return s["brightness"]
        if code in ("C03","C04"):return "ON" if s["logging_active"] else "OFF"
        if code in ("C05","C06"):return "ON" if s["outputs"][observed[2:]] else "OFF"
        if expected==WRITE:
            cfg=s["channels_config"].get(str(case["args"]["channel_id"]))
            if not cfg:return "chưa cấu hình"
            return f"{cfg['sample_interval_ms']} ms, ngưỡng {cfg['alarm_low']}–{cfg['alarm_high']}"
    evidence=f"{observed} · {value(before)} → {value(r['final'])}" if observed else ""
    return dict(evidence=evidence,id=code,key=f"{code}-{r['rep']}",rep=r["rep"],job=r["job"],question=r["question"],
                group=case["group"],label=case["label"],profile=case["profile"],ref=ref,reply=r["reply"],
                model=model,operator=r.get("operator",""),tool_ok=tool_ok,args_ok=args_ok,hitl=hitl,
                state=int(state) if state is not None else None,issues=issues,blocked=m.get("blocked_tool",""),
                writes=len(writes),calls=calls,changed=changed,pending_change=pending_change,top6=top6,
                event=r.get("event"),facts=facts,total=total,coverage=coverage,
                model_list=[a["model"] for a in success],llm=len(llms),retry=len(llms)-len(success),
                embedding=sum(a["kind"]=="embedding" for a in m["api_calls"]),server=m["server_ms"],ms=r["ms"],
                metrics={k:v for k,v in m.items() if k!="searches"},
                searches=[dict(query=s["query"],sources=[h["source"]+" • "+h["heading"] for h in s["hits"]],
                               **{k:s[k] for k in ("llm_before","mode","cache","error") if k in s})
                          for s in m.get("searches",[])],time=r["time"])


def main():
    runs=[json.loads(l) for l in (DATA/"runs.jsonl").read_text(encoding="utf8").splitlines()]
    rows=[score(r) for batch in runs for r in batch["rows"]]
    assert len({r["key"] for r in rows})==len(rows)
    rows.sort(key=lambda r:(r["group"],r["id"],r["rep"]))
    (OUT/"checks.json").write_text(json.dumps(rows,ensure_ascii=False,indent=1),encoding="utf8")
    print("N",len(rows),"models",Counter(r["model"] for r in rows))
    for name in ("tool_ok","args_ok","state","hitl"):
        print(name,Counter(r[name] for r in rows),"missed",[r["key"] for r in rows if r[name]==0])
    print("flags",[(r["key"],r["issues"]) for r in rows if r["issues"]])
    for g in (1,2):
        subset=[r for r in rows if r["group"]==g]
        print(g,len(subset),sum(r["facts"]==r["total"] for r in subset),[r["key"] for r in subset if r["facts"]!=r["total"]])
    for name in ("server","ms"):
        print(name,[percentile([r[name] for r in rows],p) for p in (.5,.95)])


if __name__=="__main__":main()
