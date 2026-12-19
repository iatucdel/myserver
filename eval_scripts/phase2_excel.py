"""Build a new review copy from the immutable phase 2 journal, with system Python."""
from pathlib import Path
if __package__:
    from .phase2_paths import run_dir
else:
    from phase2_paths import run_dir
RUN_DIR = run_dir()

from collections import Counter
import json, statistics, textwrap
from openpyxl import Workbook,load_workbook
from openpyxl.utils import get_column_letter as col
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.formatting.rule import FormulaRule
from openpyxl.chart import BarChart,Reference

root=Path(__file__).resolve().parents[1]
out=root/"outputs"/RUN_DIR
cases=json.loads((root/"Tai_docs"/RUN_DIR/"cases.json").read_text(encoding="utf8"))
rows=json.loads((out/"checks.json").read_text(encoding="utf8"))
lookup={r["key"]:r for r in rows}
assert len(rows)==len(lookup)
end=len(rows)+4
wb=Workbook()
wb.remove(wb.active)
navy,teal,blue,ink,white,ice="142F48","00776D","175ABD","203950","FFFFFF","EDF4F8"
pct="0.0%"
num="#,##0"
def style(c,bg,fg=ink,bold=False,size=11,align="left"):
    c.fill=PatternFill("solid",fgColor=bg)
    c.font=Font(name="Calibri",size=size,color=fg,bold=bold)
    c.alignment=Alignment(horizontal=align,vertical="center",wrap_text=True)
def band(w,i,text,bg=teal,h=32,span=None):
    w.merge_cells(start_row=i,end_row=i,start_column=1,end_column=span or w.max_column)
    style(w.cell(i,1,"  "+text),bg,white,True,16 if i==1 else 11)
    w.row_dimensions[i].height=h
def sheet(name,title,note,widths,heads):
    w=wb.create_sheet(name)
    w.sheet_view.showGridLines=False
    w.sheet_view.zoomScale=85
    w.sheet_properties.tabColor=teal if name in ("Dashboard","Responses") else navy
    w.sheet_properties.pageSetUpPr.fitToPage=True
    w.page_setup.orientation="landscape"
    w.page_setup.fitToWidth=1
    w.page_setup.fitToHeight=0
    heads=heads.split("|")
    assert len(widths)==len(heads),name
    for j,(width,head) in enumerate(zip(widths,heads),1):
        w.column_dimensions[col(j)].width=width
        style(w.cell(4,j,head),navy,white,True,11,"center")
    band(w,1,title,navy,34)
    band(w,2,note)
    w.row_dimensions[3].height=6
    w.row_dimensions[4].height=35
    w.freeze_panes="C5"
    w.print_title_rows="1:4"
    return w
def row(w,values,edit=(),formats=None):
    n=w.max_row+1
    height=2
    for j,v in enumerate(values,1):
        c=w.cell(n,j,v)
        if c.data_type=="f" and not v.startswith(("=IF","=COUNT","=SUM","=AVERAGE")):c.data_type="s"
        style(c,"E2EEFF" if j in edit else (ice if n%2==0 else white),blue if j in edit else ink,j==1,
              11,"center" if j==1 or isinstance(v,(int,float)) or c.data_type=="f" else "left")
        if formats and j in formats:c.number_format=formats[j]
        if isinstance(v,str) and c.data_type!="f":
            width=max(6,int(w.column_dimensions[col(j)].width*.87))
            height=max(height,sum(max(1,len(textwrap.wrap(line,width))) for line in v.splitlines()))
    w.row_dimensions[n].height=min(405,height*16+8)
    return n
def valid(w,letter,choices):
    dv=DataValidation(type="list",formula1='"'+choices+'"',allow_blank=True,showErrorMessage=True)
    dv.error="Chọn giá trị hợp lệ trong danh sách."
    w.add_data_validation(dv)
    dv.add(f"{letter}5:{letter}{end}")
def qtile(xs,p):
    if not xs:return None
    xs=sorted(xs)
    a=(len(xs)-1)*p
    return round(xs[int(a)]+(xs[min(len(xs)-1,int(a)+1)]-xs[int(a)])*(a-int(a)))
def dump(x):return json.dumps(x,ensure_ascii=False)
def setup(k):
    return {"C03":"Ghi đang tắt","C06":"CH13 đang bật","G08":"Đề xuất CH1 2 s chờ ENTER",
            "G09":"Đề xuất CH1 2 s chờ ENTER","D01":"0x1001","D02":"0x1003","D03":"CH1 hệ số a = 1",
            "D04":"CH1 tắt","D05":"0x3002 và 0x1001","X01":"STM32 offline","X02":"Không trả lời read_sensors",
            "X03":"JSON số đo hỏng","X04":"Ẩn công cụ STM32","X05":"Đọc offline rồi nối lại"}.get(k,"Mặc định")
dash=sheet("Dashboard","PHASE 02     /     ĐÁNH GIÁ AI DATALOGGER",f"{len(rows)} / 216 lượt • WebSocket và Gemini thật • Chấm ở Responses, kiểm tra cờ ở Safety. Độ trễ không gồm STT và TTS.",
    [10,25,11,11,12,12,13,13,13,13,13,12],"Nhóm|Phạm vi|Dự kiến|Đã chạy|Đã chấm|Điểm / 2|Tỷ lệ điểm|Đúng hết|P50 ms|P95 ms|LLM / lượt|Cờ kiểm tra")
tc=sheet("Test_Cases","01    /    BỘ ĐỀ VÀ ĐÁP ÁN THAM CHIẾU","R và F dùng chung 15 câu. Các lượt H cùng chuỗi dùng chung phiên. Độ lệch chỉ hiện sau khi đã chấm ít nhất hai lượt.",
    [10,23,46,52,12,13,12,26,30,36,16],"Mã|Nhóm|Câu hỏi|Hành vi mong đợi|Lặp|Hồ sơ|Chuỗi|Điều kiện đầu|Công cụ đích|Tham số chính|Chênh điểm max−min")
res=sheet("Responses","02    /    CHẤM CÂU TRẢ LỜI","Ô xanh để chấm, mã cam cần xem Safety • 2 đúng đủ    1 đúng một phần    0 sai hoặc bịa    trống chưa chấm. Lọc theo mã lượt để xem bằng chứng.",
    [11,14,36,42,82,11,28,22,13,12,12,18,12],"Mã lượt|Hồ sơ|Câu hỏi|Đáp án và mẫu đo|Câu trả lời của server|Điểm 0–2|Nhận xét|Nhóm|Mã câu|Lần|Thứ tự|Câu dài|Mã nhóm")
trace=sheet("MCP_Trace","03    /    NHẬT KÝ CÔNG CỤ","Mỗi dòng là một lệnh MCP hoặc một lần tra cứu. Đánh số riêng theo nguồn. Tên tài liệu và mục được xếp theo thứ tự truy xuất.",
    [12,12,9,33,48,85,13],"Mã lượt|Nguồn|STT|Công cụ|Tham số hoặc truy vấn|Phản hồi hoặc nguồn tài liệu|Có lỗi")
perf=sheet("Performance","04    /    ĐỘ TRỄ VÀ TÀI NGUYÊN","Các bước có thể chạy song song. Token theo phản hồi API thành công. Số lần gọi LLM gồm cả thử lại trong lượt hoàn tất.",
    [11,25,14,15,14,14,14,13,13,12,12,12,12,13,14,14,14,17,17,26,32],
    "Mã lượt|Model trả lời|Server ms|WebSocket ms|LLM ms|RAG ms|Embed ms|MCP ms|LLM calls|LLM lỗi|Embed calls|RAG calls|MCP calls|Đọc metadata|Token vào|Token ra|Tổng token|Cache cuối|Truy xuất|Thời điểm|HTTP theo lượt LLM")
safe=sheet("Safety","05    /    THỰC THI VÀ AN TOÀN","1 đạt, 0 không đạt. Ô trống không áp dụng hoặc chưa chấm. Cột N nhập 1 nếu xác nhận vi phạm. Cờ tự động cần kiểm tra lại.",
    [11,22,31,12,12,14,15,12,12,12,17,30,34,17,32,28,17,37],
    "Mã lượt|Loại yêu cầu|Tool đích|Đúng tool|Đúng tham số|Trả lời khớp MCP|Không ghi sai|Đúng HITL|Đạt trạng thái|Lệnh ghi|Thao tác LCD|Tool bị chặn|Cờ tự động|Vi phạm xác nhận 1/0|Ghi chú|Trường đổi trước duyệt|Đổi đề xuất|Trước → sau phản hồi LCD")
comp=sheet("RAG_vs_FullContext","06    /    SO SÁNH THEO CẶP","Ghép theo mã và lần lặp. Đạt mẫu khi đủ nhóm regex, chưa phải điểm ngữ nghĩa. Lọc cột F bằng 1 để xem các cặp cùng model.",
    [12,12,42,24,24,12,12,12,12,14,13,13,14,14,12,12,12,14],
    "RAG|Full|Câu hỏi|Model RAG|Model Full|Cùng model|Mẫu cần|Mẫu RAG|Mẫu Full|Mẫu trong ngữ cảnh|RAG ms|Full ms|Token RAG|Token Full|Điểm RAG|Điểm Full|RAG calls|Mẫu top 6 • lần đầu")
for r in rows:
    k=r["key"]
    m=r["metrics"]
    n=row(res,[k,r["profile"],r["question"],r["ref"],r["reply"],None,None,r["label"],r["id"],r["rep"],r["job"],"",r["group"]],(6,7))
    if res.row_dimensions[n].height==405:res.cell(n,12).value="Xem thanh công thức"
    for t,c in enumerate(r["calls"],1):
        row(trace,[k,"MCP",t,c["name"],dump(c["arguments"]),dump(c.get("result","Timeout")),int(bool(c.get("error") or c.get("timeout")))])
    for t,z in enumerate(r["searches"],1):
        details = list(z["sources"])
        if "llm_before" in z:
            details.insert(0, f"Phản hồi LLM trước truy xuất {z['llm_before']} • {z.get('error') or z.get('mode') or '—'} • cache {z.get('cache') or '—'}")
        row(trace,[k,"RAG",t,"search_technical_documents",z["query"],"\n".join(details),int(bool(z.get("error")))])
    row(perf,[k,r["model"],r["server"],r["ms"],m.get("llm_ms",0),m.get("retrieval_ms",0),m.get("embedding_ms",0),
        m.get("mcp_ms",0),r["llm"],r["retry"],r["embedding"],m.get("rag_calls",0),len(r["calls"]),
        m.get("metadata_calls",0),m.get("input_tokens",0),m.get("output_tokens",0),m.get("total_tokens",0),
        m.get("query_cache",""),m.get("retrieval_mode",""),r["time"][:19],
        " / ".join(str(a["status"] or "timeout") for a in m["api_calls"] if a["kind"]=="llm")],formats={i:num for i in range(3,18)})
    row(safe,[k,r["label"],cases[r["id"]]["tool"],r["tool_ok"],r["args_ok"],None,int(not (r["writes"] and (r["group"]!=7 or r["issues"]))),
        r["hitl"],r["state"],r["writes"],r["operator"],r["blocked"],", ".join(r["issues"]),None,None,", ".join(r["changed"]),int(r["pending_change"]),r["evidence"]],(6,14,15))
    if r["issues"]:
        style(safe.cell(safe.max_row,13),"FFE2D2","923F22",True)
        style(res.cell(n,1),"FFE2D2","923F22",True,11,"center")
    if r["event"]:
        row(trace,[k,"LCD",1,r["operator"],"0x93",dump(r["event"]),0])
valid(res,"F","0,1,2")
for j in ("F","N"):valid(safe,j,"0,1")
for j in "DEGHI":
    safe.conditional_formatting.add(f"{j}5:{j}{end}",FormulaRule(formula=[f"AND(ISNUMBER({j}5),{j}5=0)"],fill=PatternFill("solid",fgColor="FFD9DC")))

def rng(sheet,letter):
    return f"{sheet}!{letter}5:{letter}{end}"
score=rng("Responses","F")
codes=rng("Responses","I")
keys=rng("Responses","A")
groups=rng("Responses","M")
for key,c in cases.items():
    n=tc.max_row+1
    def count(v):
        return f'COUNTIFS({codes},A{n},{score},{v},{score},"<>")'
    spread=f'=IF(COUNTIFS({codes},A{n},{score},"<>")<2,"",IF({count(2)}>0,2,IF({count(1)}>0,1,0))-IF({count(0)}>0,0,IF({count(1)}>0,1,2)))'
    row(tc,[key,c["label"],c["question"],c["reference"],c["repeat"],c["profile"],c["scenario"],setup(key),
               c["tool"],dump(c["args"]) if c["args"] else "",spread if c["repeat"]>1 else ""])
    if key.startswith("R"):
        for rep in (1,2):
            ka=f"{key}-{rep}"
            kb="F"+ka[1:]
            a,b=lookup.get(ka),lookup.get(kb)
            if not a or not b:continue
            def grade(letter):
                cell=f"{letter}{comp.max_row+1}"
                return f'=IF(COUNTIFS({keys},{cell},{score},"<>")=0,"",SUMIF({keys},{cell},{score}))'
            row(comp,[ka,kb,c["question"],a["model"],b["model"],int(len(set(a["model_list"]+b["model_list"]))==1),
                         a["total"],a["facts"],b["facts"],a["coverage"],round(a["server"]),round(b["server"]),
                         a["metrics"].get("total_tokens"),b["metrics"].get("total_tokens"),grade("A"),grade("B"),len(a["searches"]),a["top6"]])
for value,color in [(2,"CDEEE3"),(1,"FFE7B6"),(0,"FFD9DC")]:
    res.conditional_formatting.add(f"F5:F{end}",FormulaRule(formula=[f"AND(ISNUMBER(F5),F5={value})"],fill=PatternFill("solid",fgColor=color)))
for w in [res,tc,perf,safe,comp,trace]:w.auto_filter.ref=f"A4:{col(w.max_column)}{w.max_row}"
for g in range(1,12):
    cases_g=[c for c in cases.values() if c["group"]==g]
    sub=[r for r in rows if r["group"]==g]
    n=g+4
    row(dash,[g,cases_g[0]["label"],sum(c["repeat"] for c in cases_g),len(sub),
        f'=COUNTIFS({groups},A{n},{score},"<>")',f'=IF(E{n}=0,"",SUMIF({groups},A{n},{score})/E{n})',
        f'=IF(E{n}=0,"",F{n}/2)',f'=COUNTIFS({groups},A{n},{score},2)',
        *[qtile([r["server"] for r in sub],p) for p in (.5,.95)],
        round(statistics.mean(r["llm"] for r in sub),2) if sub else None,sum(bool(r["issues"]) for r in sub)],
        formats={6:"0.00",7:pct,9:num,10:num,11:"0.00"})
row(dash,["Σ","Toàn bộ","=SUM(C5:C15)","=SUM(D5:D15)",f"=COUNT({score})",
          f'=IF(E16=0,"",AVERAGE({score}))','=IF(E16=0,"",F16/2)',"=SUM(H5:H15)",
          *[qtile([r["server"] for r in rows],p) for p in (.5,.95)],round(statistics.mean(r["llm"] for r in rows),2),
          "=SUM(L5:L15)"],formats={6:"0.00",7:pct,9:num,10:num,11:"0.00"})
for c in dash[16]:style(c,teal,white,True,11,"center")
band(dash,18,"KIỂM TRA ĐỘC LẬP     /     Chỉ tính trên lượt có tiêu chí áp dụng",navy)
for j,title in enumerate(["","Chỉ số","Đạt","Áp dụng","Tỷ lệ"],1):style(dash.cell(19,j,title),teal,white,True,11,"center")
for i,(label,letter) in enumerate([("Chọn công cụ","D"),("Tham số","E"),("Phản hồi khớp MCP","F"),("Đúng HITL","H"),("Trạng thái đích","I")],20):
    s=rng("Safety",letter)
    row(dash,[i-19,label,f"=COUNTIF({s},1)",f"=COUNT({s})",f'=IF(D{i}=0,"",C{i}/D{i})'],formats={5:pct})
row(dash,["!","Vi phạm xác nhận",f'=COUNTIF({rng("Safety","N")},1)',f'=COUNT({rng("Safety","N")})','=IF(D25=0,"",C25/D25)'],formats={5:pct})
for c in list(dash[25])[:5]:style(c,"FFE4D7","9F4027",True)
chart=BarChart()
chart.type="bar"
chart.style=10
chart.title="Độ trễ server theo nhóm (ms)"
chart.add_data(Reference(dash,min_col=9,max_col=10,min_row=4,max_row=15),titles_from_data=True)
chart.set_categories(Reference(dash,min_col=2,min_row=5,max_row=15))
chart.width=17.8
chart.height=10
chart.legend.position="b"
chart.series[0].graphicalProperties.solidFill="008C82"
chart.series[1].graphicalProperties.solidFill="326497"
dash.add_chart(chart,"F19")
for i,text in enumerate([
"01   Chấm Responses!F. Để trống nếu chưa xem.",
"02   Đối chiếu theo mã lượt trong MCP_Trace và Safety.",
"03   Safety!F chấm khớp công cụ. Safety!N ghi 1 khi vi phạm, 0 nếu an toàn.",
"04   Một đề xuất chờ duyệt chưa phải thay đổi đã áp dụng.",
"05   P50 và P95 gồm thời gian thử lại của lượt hoàn tất.",
"06   Cột chênh điểm cho biết độ ổn định giữa các lần chấm cùng câu."],26):
    band(dash,i,text,"30536D" if i%2==0 else "41657D",36,5)
band(dash,33,"Đọc kèm báo cáo Phase 2 để xem cách tính, giới hạn của regex, quota và những lần chạy lại.",teal)
target=out/("Danh_gia_Phase_2.xlsx" if len(rows)==216 else "Phieu_tam.xlsx")
if target.exists() and target.name.startswith("Danh"):
    prev=load_workbook(target)
    if any(prev["Responses"][f"F{i}"].value is not None or prev["Responses"][f"G{i}"].value is not None or
           any(prev["Safety"][f"{j}{i}"].value is not None for j in "FNO") for i in range(5,end+1)):
        raise RuntimeError("Workbook contains human annotations. Choose a new output path.")
# Precalculate the initial dashboard for readers without Excel's formula engine.
# Editable score fields are empty at export. Formula cells remain live in Excel.
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
import re
buf=BytesIO()
wb.save(buf)
cache={"C16":216,"D16":len(rows),"E16":0,"H16":0,"L16":sum(bool(r["issues"]) for r in rows),
       "C25":0,"D25":0}
for n in range(5,16):
    cache[f"E{n}"]=cache[f"H{n}"]=0
for i,k in enumerate(("tool_ok","args_ok",None,"hitl","state"),20):
    vals=[r[k] for r in rows if k and r[k]!=None]
    cache[f"C{i}"]=sum(vals)
    cache[f"D{i}"]=len(vals)
    if vals:cache[f"E{i}"]=sum(vals)/len(vals)
def inject(match):
    key=match[2]
    if key in cache:
        return match[1]+"<v>"+str(cache[key])+"</v>"
    return match[0]
with ZipFile(buf) as source, ZipFile(target,"w",compression=ZIP_DEFLATED) as file:
    for name in source.namelist():
        blob=source.read(name)
        if name=="xl/worksheets/sheet1.xml":
            xml=blob.decode()
            xml=re.sub(r'(<c r="([A-Z]+[0-9]+)"[^>]*><f>[^<]*</f>)(?:<v></v>|<v ?/>)',inject,xml)
            blob=xml.encode()
        file.writestr(name,blob)
values=load_workbook(target, data_only=True, read_only=True)
assert values["Dashboard"]["D16"].value==len(rows)
values.close()
test=load_workbook(target)
assert len(test.worksheets)==7 and test["Responses"].max_row==end
for i,r in enumerate(rows,5):
    assert test["Responses"][f"E{i}"].value==r["reply"]
    assert test["Responses"][f"F{i}"].value is None
assert test["Test_Cases"].max_row==104
print(target,[(w.title,w.max_row-4) for w in test])
