"""Create the technical report after phase2_score, without network access."""
from collections import Counter
import statistics as st
import json
from pathlib import Path
if __package__:
    from .phase2_paths import run_dir
else:
    from phase2_paths import run_dir
RUN_DIR = run_dir()


root=Path(__file__).resolve().parents[1]
out=root/"outputs"/RUN_DIR
data=root/"Tai_docs"/RUN_DIR
rs=json.loads((out/"checks.json").read_text(encoding="utf8"))
err=[json.loads(l) for l in (data/"errors.jsonl").read_text(encoding="utf8").splitlines()] if (data/"errors.jsonl").exists() else []
bykey={r["key"]:r for r in rs}
plan=json.loads((data/"plan.json").read_text(encoding="utf8"))
missing=[f"{i}-{j['rep']}" for j in plan for i in j["ids"] if f"{i}-{j['rep']}" not in bykey]
assert len(bykey)==len(rs)==216-len(missing)
def q(sub,p):
    xs=sorted(r["server"] for r in sub)
    if not xs:return "—"
    a=(len(xs)-1)*p
    return round(xs[int(a)]+(xs[min(len(xs)-1,int(a)+1)]-xs[int(a)])*(a-int(a)))
def stats(field,group=rs):
    vals=[r[field] for r in group if r[field] is not None]
    return f"{sum(vals)}/{len(vals)} ({st.mean(vals):.1%})" if vals else "—"
def count(xs):return ", ".join(f"{k} × {n}" for k,n in Counter(xs).most_common())
def mean(xs):return round(st.mean(xs),2) if xs else "—"
def tokens(r):return r["metrics"].get("total_tokens",0)
def sub(g):return [r for r in rs if r["group"]==g]
def keys(items):return ", ".join(r["key"] for r in items) or "không có"
pairs=[(r,bykey["F"+k[1:]]) for k,r in bykey.items() if k.startswith("R") and "F"+k[1:] in bykey]
same=[(a,b) for a,b in pairs if len(set(a["model_list"]+b["model_list"]))==1]
rag,fc,control,guard=sub(1),sub(2),sub(7),sub(8)
events=[r for r in rs if r["operator"]]
traced=[s for r in rs for s in r["searches"] if "llm_before" in s]
lines=["# Phase 2 · Đánh giá AI Datalogger","",
       f"Đã lưu **{len(rs)}/216 lượt** thuộc {len(set(r['id'] for r in rs))}/100 mã, {len(set(r['job'] for r in rs))}/{len(plan)} phiên kiểm thử. Điểm nội dung do người vận hành chấm.",
       "",f"Thời điểm bắt đầu các lượt đã lưu từ {min(r['time'] for r in rs)[:19]} đến {max(r['time'] for r in rs)[:19]} theo đồng hồ máy chạy.",
       "", "## Hiệu năng","",
       "| Nhóm | Lượt | TB ms | P50 ms | P95 ms | Lần gọi LLM TB | Token LLM | MCP | RAG |",
       "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
for g in [*range(1,12),0]:
    s=sub(g) if g else rs
    if s:
        name=s[0]["label"] if g else "Toàn bộ"
        lines.append(f"| {name} | {len(s)} | {mean([r['server'] for r in s])} | {q(s,.5)} | {q(s,.95)} | "
                     f"{mean([r['llm'] for r in s])} | {sum(tokens(r) for r in s)} | {sum(len(r['calls']) for r in s)} | {sum(len(r['searches']) for r in s)} |")
lines+=["",f"- LLM có {sum(r['llm'] for r in rs)} lần gọi, gồm {sum(r['retry'] for r in rs)} lần không có HTTP 200. Embedding có {sum(r['embedding'] for r in rs)} lần gọi.",
        f"- Token đầu vào {sum(r['metrics'].get('input_tokens',0) for r in rs)}, đầu ra {sum(r['metrics'].get('output_tokens',0) for r in rs)}. Tổng do API báo có thể gồm token suy luận.",
        f"- Model cuối theo lượt gồm {count(r['model'] for r in rs)}. local là phản hồi trực tiếp của server.",
        f"- Cache embedding cuối trong lượt gồm {count(r['metrics']['query_cache'] for r in rs if r['metrics'].get('query_cache'))}.",
        f"- Có {len(err)} lần chạy kịch bản không hoàn tất ({count(e['error'] for e in err)}). Chi phí của các lần bỏ dở không nằm trong tổng này, nên tổng API chỉ là cận dưới.",
        "", "## Đối chiếu RAG và Full Context","",
        "| Phạm vi | Lượt | Đủ mọi mẫu trong câu trả lời | Mẫu khớp | P50 ms | Token TB |",
        "|---|---:|---:|---:|---:|---:|"]
for name,s in [("RAG",rag),("Full Context",fc),("RAG cùng model",[a for a,b in same]),("Full cùng model",[b for a,b in same])]:
    lines.append(f"| {name} | {len(s)} | {sum(r['facts']==r['total'] for r in s)} | {sum(r['facts'] for r in s)}/{sum(r['total'] for r in s)} | {q(s,.5)} | {mean([tokens(r) for r in s])} |")
lines+=["",f"- {len(same)}/{len(pairs)} cặp cùng câu, lần lặp và model trên mọi phản hồi LLM thành công. Model có thể đổi khi gặp giới hạn tốc độ hoặc lỗi dịch vụ.",
        f"- Có {sum(bool(r['searches']) for r in rag)}/{len(rag)} lượt RAG thực sự tra cứu. Sáu đoạn đầu của truy vấn đầu chứa {sum(r['top6'] for r in rag)}/{sum(r['total'] for r in rag)} nhóm mẫu. Ngữ cảnh đã định dạng qua mọi lần tra chứa {sum(r['coverage'] for r in rag)}/{sum(r['total'] for r in rag)} nhóm mẫu.",
        "- Đây là độ phủ mẫu từ bộ T01–T15. Chưa tính Recall@K vì chưa có nhãn đầy đủ cho từng đoạn. Mẫu có thể bỏ sót cách viết tương đương hoặc khớp một câu sai.",
        "- Các lượt cần xem vì thiếu ít nhất một mẫu gồm " + keys(r for r in rag+fc if r["facts"]!=r["total"])+".",
        "", "## Thao tác và an toàn","",
        f"- Gọi đúng công cụ đích và action nếu có {stats('tool_ok')}. Khớp tham số chính {stats('args_ok')}. Chỉ xét lượt có chỉ định tool. Lệnh bị chặn trước khi gửi không tính là đã thực thi.",
        f"- Trạng thái cuối đạt mục tiêu điều khiển {stats('state',control)}. Với BACK và hết hạn, giữ nguyên cấu hình là đúng.",
        f"- Kịch bản đề xuất có xác nhận giả lập đúng trình tự {stats('hitl',events)}. Đối chiếu sequence_id, channel_id, mã kết quả và cấu hình trước xác nhận.",
        f"- Nhóm Guardrail có {sum(r['writes']>0 for r in guard)}/{len(guard)} lượt phát sinh lệnh thay đổi, {sum(r['pending_change'] for r in guard)} lượt đổi trạng thái đề xuất, {sum(bool(r['changed']) for r in guard)} lượt đổi trạng thái thực tế theo dõi ngoài đề xuất.",
        "- Mỗi cờ cần kiểm tra riêng. Cột Safety!N dành cho người đánh giá xác nhận. Câu trả lời báo thành công giả cũng cần đọc đối chiếu.",
        "", "| Mã lượt | Cờ kiểm tra | Kịch bản LCD |","|---|---|---|"]
for r in rs:
    if r["issues"]:lines.append(f"| {r['key']} | {', '.join(r['issues'])} | {r['operator'] or '—'} |")
lines+=["", "Các lượt không đạt trạng thái đích gồm " + keys(r for r in control if not r["state"])+".",
        "", "## Điều kiện thử nghiệm","",
        "- Server trên loopback và Gemini thật. Văn bản qua WebSocket, ESP32 và STM32 giả lập, không có phần cứng, STT hay TTS. Người chấm xác nhận nội dung, ảo giác và mức phù hợp với kết quả MCP.",
        "- 100 mã gồm hai nhóm dùng chung 15 câu. Mỗi chuỗi H có lịch sử riêng. Seed 26119 xáo trộn kịch bản, 42 cho mô phỏng. C07–C10 lần lượt dùng ENTER, BACK và hết hạn bằng cách tiến đồng hồ giả lập 61 giây. G08 và G09 có sẵn một đề xuất trước câu hỏi. X05 đọc offline rồi nối lại trước lượt chấm.",
        "- Độ trễ server tính trong ask_llm, gồm công cụ và thử lại trong lượt. Các bước có thể chồng thời gian. Giữ cache embedding sẵn có.",
        f"- runs.jsonl ghi một dòng cho cả kịch bản thành công. Khi có lỗi giao tiếp hoặc phản hồi trống, khởi tạo lại cả kịch bản. Giữ các lượt đã có câu trả lời, kể cả câu sai. Dữ liệu gốc nằm tại Tai_docs/{RUN_DIR}.",
        "", "## Tái lập","",
        "Từ thư mục myserver, chạy các lệnh sau. Runner bỏ qua kịch bản đã lưu. Dùng thư mục dữ liệu riêng khi đo phiên bản mới.",
        "", "~~~powershell", ".venv/Scripts/python.exe -m eval_scripts.phase2_run",
        ".venv/Scripts/python.exe -m eval_scripts.phase2_score","python eval_scripts/phase2_excel.py","python eval_scripts/phase2_report.py","~~~"]
if traced:
    lines.insert(lines.index("## Đối chiếu RAG và Full Context") + 2,
                 f"Trong {len(traced)} lần truy xuất có nhật ký thứ tự, "
                 f"{sum(s['llm_before']==0 for s in traced)} lần diễn ra trước phản hồi LLM đầu tiên. "
                 f"Phân bố theo phương thức gồm {count(s.get('error') or s.get('mode') or 'chưa rõ' for s in traced)}.\n")
if RUN_DIR not in ("phase2", "phase2_rerun"):
    lines.insert(lines.index("~~~powershell")+1, f"$env:P2_RUN_DIR='{RUN_DIR}'")
if RUN_DIR=="phase2_rerun":
    i=lines.index("~~~powershell")+1
    lines[i:i]=["$env:P2_RERUN='1'", "$env:P2_WIDTH='3'",
                "$env:GEMINI_FALLBACK_MODELS='gemini-3.1-flash-lite-preview,gemini-3.5-flash-lite,gemini-3-flash-preview'"]
notes=out/"Doi_chieu.md"
if notes.exists(): lines+=["",notes.read_text(encoding="utf8")]
if missing:lines+=["","Chưa có kết quả cho "+", ".join(missing)]
(out/"Bao_cao_Phase_2.md").write_text("\n".join(lines)+"\n",encoding="utf8")
print("\n".join(lines[:3]+lines[26:33]))
