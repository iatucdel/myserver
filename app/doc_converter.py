import argparse
import asyncio
import base64
from datetime import datetime
import io
import logging
import mimetypes
import os
from pathlib import Path
import re
from typing import Any, Callable
import xml.etree.ElementTree as ET
import zipfile
from dotenv import load_dotenv
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
import httpx

load_dotenv()

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/tools", tags=["tools"])

DATASHEET_DIR = Path(__file__).resolve().parents[1] / "datasheet"
DATASHEET_FILES_DIR = DATASHEET_DIR / "files"
DATASHEET_MD_DIR = DATASHEET_DIR / "md_files"
INLINE_LIMIT_BYTES = 15 * 1024 * 1024  # 15 MB inlineData cutoff; larger files use Gemini Files API
MAX_TEXT_CHUNK_CHARS = 18000

EXTENSION_MIME_FALLBACKS = {
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
    ".json": "application/json",
    ".txt": "text/plain",
    ".log": "text/plain",
    ".c": "text/plain",
    ".h": "text/plain",
    ".cpp": "text/plain",
    ".py": "text/plain",
    ".html": "text/html",
    ".htm": "text/html",
    ".xml": "application/xml",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

DEFAULT_CONVERSION_PROMPT = (
    "Hãy chuyển toàn bộ nội dung tài liệu/hình ảnh đính kèm sang định dạng Markdown (.md) "
    "sạch sẽ, rõ ràng và có cấu trúc để dùng làm tài liệu README / cơ sở tri thức.\n"
    "Yêu cầu:\n"
    "- Giữ nguyên chính xác mọi thông số kỹ thuật, bảng mã lỗi, sơ đồ chân, đơn vị đo và thuật ngữ gốc.\n"
    "- Trình bày bảng biểu bằng Markdown table, tiêu đề phân cấp (#, ##, ###), danh sách và khối code hợp lý.\n"
    "- Không bịa thêm thông tin không có trong tài liệu gốc.\n"
    "- Chỉ trả về trực tiếp nội dung Markdown, không bọc toàn bộ câu trả lời trong ```markdown ... ```."
)

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_X_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _docx_paragraph_text(elem: ET.Element) -> str:
    """Collect text runs inside a Word XML element preserving tabs and line breaks."""
    parts: list[str] = []
    for node in elem.iter():
        if node.tag == f"{_W_NS}t" and node.text:
            parts.append(node.text)
        elif node.tag == f"{_W_NS}tab":
            parts.append("\t")
        elif node.tag in (f"{_W_NS}br", f"{_W_NS}cr"):
            parts.append("\n")
    return "".join(parts).strip()


def _extract_docx_text(file_bytes: bytes) -> str:
    """Extract headings, paragraphs, and tables from a .docx archive via Python stdlib."""
    with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError("File .docx không hợp lệ (thiếu word/document.xml).")
        root = ET.fromstring(zf.read("word/document.xml"))

    body = root.find(f"{_W_NS}body")
    if body is None:
        return ""

    blocks: list[str] = []
    for child in body:
        if child.tag == f"{_W_NS}p":
            text = _docx_paragraph_text(child)
            if not text:
                continue
            p_style = child.find(f"{_W_NS}pPr/{_W_NS}pStyle")
            style_val = p_style.attrib.get(f"{_W_NS}val", "") if p_style is not None else ""
            heading_match = re.match(r"^(?:Heading|heading)\s*([1-6])$", style_val)
            if heading_match:
                prefix = "#" * int(heading_match.group(1))
                blocks.append(f"{prefix} {text}")
            elif style_val.lower() == "title":
                blocks.append(f"# {text}")
            elif style_val.lower() == "subtitle":
                blocks.append(f"## {text}")
            else:
                blocks.append(text)

        elif child.tag == f"{_W_NS}tbl":
            rows: list[list[str]] = []
            for tr in child.findall(f"{_W_NS}tr"):
                cells: list[str] = []
                for tc in tr.findall(f"{_W_NS}tc"):
                    cell_lines = [
                        _docx_paragraph_text(p)
                        for p in tc.findall(f"{_W_NS}p")
                    ]
                    cell_text = " ".join(line for line in cell_lines if line)
                    cell_text = re.sub(r"\s+", " ", cell_text).replace("|", "\\|").strip()
                    cells.append(cell_text)
                if any(cells):
                    rows.append(cells)

            if rows:
                col_count = max(len(r) for r in rows)
                padded = [r + [""] * (col_count - len(r)) for r in rows]
                table_lines = [
                    "| " + " | ".join(padded[0]) + " |",
                    "| " + " | ".join(["---"] * col_count) + " |",
                ]
                for row in padded[1:]:
                    table_lines.append("| " + " | ".join(row) + " |")
                blocks.append("\n".join(table_lines))

    return "\n\n".join(blocks)


def _xlsx_col_index(cell_ref: str) -> int:
    col = 0
    for ch in cell_ref:
        if "A" <= ch.upper() <= "Z":
            col = col * 26 + (ord(ch.upper()) - ord("A") + 1)
        else:
            break
    return max(0, col - 1)


def _extract_xlsx_text(file_bytes: bytes) -> str:
    """Extract worksheet tables from a .xlsx archive via Python stdlib."""
    with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            s_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in s_root.findall(f"{_X_NS}si"):
                text = "".join(t.text or "" for t in si.iter(f"{_X_NS}t"))
                shared_strings.append(text.strip())

        sheet_names = sorted(
            name for name in zf.namelist() if re.match(r"^xl/worksheets/sheet\d+\.xml$", name)
        )
        if not sheet_names:
            raise ValueError("File .xlsx không chứa worksheet nào.")

        sections: list[str] = []
        for idx, sheet_path in enumerate(sheet_names, start=1):
            ws_root = ET.fromstring(zf.read(sheet_path))
            rows: list[list[str]] = []
            for row_el in ws_root.findall(f".//{_X_NS}sheetData/{_X_NS}row"):
                row_map: dict[int, str] = {}
                for cell in row_el.findall(f"{_X_NS}c"):
                    col_idx = _xlsx_col_index(cell.attrib.get("r", "A1"))
                    ctype = cell.attrib.get("t", "")
                    val = ""
                    if ctype == "s":
                        v_el = cell.find(f"{_X_NS}v")
                        if v_el is not None and v_el.text and v_el.text.isdigit():
                            s_idx = int(v_el.text)
                            val = shared_strings[s_idx] if s_idx < len(shared_strings) else ""
                    elif ctype == "inlineStr":
                        val = "".join(t.text or "" for t in cell.iter(f"{_X_NS}t"))
                    else:
                        v_el = cell.find(f"{_X_NS}v")
                        if v_el is not None and v_el.text:
                            val = v_el.text
                    row_map[col_idx] = re.sub(r"\s+", " ", val).replace("|", "\\|").strip()
                if row_map:
                    max_c = max(row_map) + 1
                    row_vals = [row_map.get(c, "") for c in range(max_c)]
                    if any(row_vals):
                        rows.append(row_vals)

            if rows:
                col_count = max(len(r) for r in rows)
                padded = [r + [""] * (col_count - len(r)) for r in rows]
                lines = [
                    f"## Sheet {idx}",
                    "| " + " | ".join(padded[0]) + " |",
                    "| " + " | ".join(["---"] * col_count) + " |",
                ]
                for row in padded[1:]:
                    lines.append("| " + " | ".join(row) + " |")
                sections.append("\n".join(lines))

    return "\n\n".join(sections)


def _extract_pptx_text(file_bytes: bytes) -> str:
    """Extract text per slide from a .pptx archive via Python stdlib."""
    with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
        slide_names = sorted(
            (name for name in zf.namelist() if re.match(r"^ppt/slides/slide\d+\.xml$", name)),
            key=lambda s: int(re.search(r"(\d+)\.xml$", s).group(1)),
        )
        if not slide_names:
            raise ValueError("File .pptx không chứa slide nào.")

        sections: list[str] = []
        for idx, slide_path in enumerate(slide_names, start=1):
            s_root = ET.fromstring(zf.read(slide_path))
            texts = [
                re.sub(r"\s+", " ", t.text).strip()
                for t in s_root.iter(f"{_A_NS}t")
                if t.text and t.text.strip()
            ]
            if texts:
                sections.append(f"## Slide {idx}\n" + "\n".join(texts))

    return "\n\n".join(sections)


OFFICE_EXTRACTORS: dict[str, Callable[[bytes], str]] = {
    ".docx": _extract_docx_text,
    ".xlsx": _extract_xlsx_text,
    ".pptx": _extract_pptx_text,
}


def _split_text_chunks(text: str, max_chars: int = MAX_TEXT_CHUNK_CHARS) -> list[str]:
    """Split large text along paragraph boundaries so Gemini outputs stay complete."""
    if len(text) <= max_chars:
        return [text]

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for para in text.split("\n\n"):
        if len(para) > max_chars:
            if current:
                chunks.append("\n\n".join(current))
                current, current_len = [], 0
            for off in range(0, len(para), max_chars):
                chunks.append(para[off : off + max_chars])
            continue

        added = len(para) + (2 if current else 0)
        if current_len + added > max_chars and current:
            chunks.append("\n\n".join(current))
            current = [para]
            current_len = len(para)
        else:
            current.append(para)
            current_len += added

    if current:
        chunks.append("\n\n".join(current))
    return chunks


def detect_mime_type(filename: str, content_type: str | None = None) -> str:
    """Resolve MIME type from filename extension, falling back to HTTP content_type."""
    ext = Path(filename).suffix.lower()
    if ext in EXTENSION_MIME_FALLBACKS:
        return EXTENSION_MIME_FALLBACKS[ext]

    guessed, _ = mimetypes.guess_type(filename)
    if guessed:
        return guessed

    if content_type and content_type != "application/octet-stream":
        return content_type.split(";", 1)[0].strip()

    return "application/octet-stream"


def _is_text_mime(mime_type: str) -> bool:
    return mime_type.startswith("text/") or mime_type in (
        "application/json",
        "application/xml",
        "application/javascript",
    )


def _strip_outer_markdown_fence(text: str) -> str:
    """Remove an outer ```markdown ... ``` wrapper if the model added one."""
    stripped = text.strip()
    match = re.match(
        r"^```(?:markdown|md)?\s*\n(.*?)\n```\s*$",
        stripped,
        flags=re.DOTALL | re.IGNORECASE,
    )
    return match.group(1).strip() if match else stripped


def sanitize_output_stem(name: str) -> str:
    """Sanitize filename stem to prevent path traversal and invalid Windows characters."""
    stem = Path(name).stem.strip()
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", stem)
    stem = stem.strip(". ")
    return stem or "document"


def sanitize_filename(name: str) -> str:
    """Sanitize full filename while keeping a safe file extension."""
    stem = sanitize_output_stem(name)
    ext = re.sub(r"[^A-Za-z0-9.]", "", Path(name).suffix)
    return f"{stem}{ext}"


async def _upload_to_gemini_files(
    file_bytes: bytes,
    mime_type: str,
    display_name: str,
    api_key: str,
) -> tuple[str, str]:
    """Upload large file via Gemini Files API resumable upload. Returns (file_uri, resource_name)."""
    init_url = "https://generativelanguage.googleapis.com/upload/v1beta/files"
    init_headers = {
        "x-goog-api-key": api_key,
        "X-Goog-Upload-Protocol": "resumable",
        "X-Goog-Upload-Command": "start",
        "X-Goog-Upload-Header-Content-Length": str(len(file_bytes)),
        "X-Goog-Upload-Header-Content-Type": mime_type,
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=120.0) as client:
        init_resp = await client.post(
            init_url,
            headers=init_headers,
            json={"file": {"display_name": display_name}},
        )
        if init_resp.is_error:
            raise RuntimeError(
                f"Gemini Files init error ({init_resp.status_code}): {init_resp.text[:400]}"
            )
        upload_url = init_resp.headers["x-goog-upload-url"]

        up_resp = await client.post(
            upload_url,
            headers={
                "Content-Length": str(len(file_bytes)),
                "X-Goog-Upload-Offset": "0",
                "X-Goog-Upload-Command": "upload, finalize",
            },
            content=file_bytes,
        )
        if up_resp.is_error:
            raise RuntimeError(
                f"Gemini Files upload error ({up_resp.status_code}): {up_resp.text[:400]}"
            )
        file_info = up_resp.json()["file"]
        return file_info["uri"], file_info["name"]


async def _delete_gemini_file(resource_name: str, api_key: str) -> None:
    """Best-effort cleanup of temporary uploaded file in Gemini Files API."""
    url = f"https://generativelanguage.googleapis.com/v1beta/{resource_name}"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            await client.delete(url, headers={"x-goog-api-key": api_key})
    except Exception as exc:
        logger.debug("Could not delete temporary Gemini file %s: %s", resource_name, exc)


async def _call_gemini_generate(
    parts: list[dict[str, Any]],
    model_name: str,
    api_key: str,
    label: str,
) -> str:
    """Call Gemini generateContent with 429/503 retries and redacted error reporting."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    payload = {"contents": [{"role": "user", "parts": parts}]}

    async with httpx.AsyncClient(timeout=120.0) as client:
        max_attempts = 3
        resp: httpx.Response | None = None
        for attempt in range(max_attempts):
            resp = await client.post(
                url,
                headers={"x-goog-api-key": api_key},
                json=payload,
            )
            if resp.status_code in (429, 503) and attempt < max_attempts - 1:
                wait_s = 1.5 * (attempt + 1)
                logger.warning(
                    "Gemini API returned %d for %s; retrying in %.1fs (%d/%d)",
                    resp.status_code,
                    label,
                    wait_s,
                    attempt + 1,
                    max_attempts,
                )
                await asyncio.sleep(wait_s)
                continue
            if resp.is_error:
                raise RuntimeError(
                    f"Gemini API error ({resp.status_code}): {resp.text[:400]}"
                )
            break

        assert resp is not None
        candidates = resp.json().get("candidates", [])
        if not candidates:
            raise RuntimeError("Gemini không trả về nội dung Markdown nào.")
        resp_parts = candidates[0].get("content", {}).get("parts", [])
        return _strip_outer_markdown_fence("".join(p.get("text", "") for p in resp_parts))


async def convert_bytes_to_markdown(
    file_bytes: bytes,
    filename: str,
    mime_type: str | None = None,
    instruction: str = "",
    model: str | None = None,
) -> tuple[str, str]:
    """Convert raw file bytes into Markdown via Gemini generateContent. Returns (markdown, resolved_mime)."""
    if not file_bytes:
        raise ValueError("File rỗng, không có dữ liệu để chuyển đổi.")

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise ValueError("Chưa cấu hình GEMINI_API_KEY trong file .env")

    ext = Path(filename).suffix.lower()
    resolved_mime = detect_mime_type(filename, mime_type)
    model_name = model or os.getenv("GEMINI_MODEL", "gemini-3-flash-preview")

    base_prompt = DEFAULT_CONVERSION_PROMPT
    if instruction.strip():
        base_prompt = f"{base_prompt}\n\nYêu cầu bổ sung từ người dùng: {instruction.strip()}"

    # Office files (.docx, .xlsx, .pptx) are ZIP archives not accepted directly by Gemini API:
    # extract structured text/tables first, then polish & structure as Markdown via Gemini in chunks.
    text_payload: str | None = None
    if ext in OFFICE_EXTRACTORS:
        text_payload = await asyncio.to_thread(OFFICE_EXTRACTORS[ext], file_bytes)
        if not text_payload.strip():
            raise ValueError(f"Không trích xuất được nội dung văn bản từ {filename}.")
    elif _is_text_mime(resolved_mime):
        text_payload = file_bytes.decode("utf-8", errors="replace")

    if text_payload is not None:
        chunks = _split_text_chunks(text_payload)
        md_chunks: list[str] = []
        total = len(chunks)
        for idx, chunk in enumerate(chunks, start=1):
            chunk_note = f"\n(Phần {idx}/{total} của tài liệu '{filename}', hãy giữ liền mạch, không lặp lại lời mở đầu.)" if total > 1 else ""
            parts = [
                {"text": f"{base_prompt}{chunk_note}"},
                {"text": f"Tên file: {filename}\n\n{chunk}"},
            ]
            md_chunks.append(
                await _call_gemini_generate(parts, model_name, api_key, f"{filename} [{idx}/{total}]")
            )
        return "\n\n".join(md_chunks), resolved_mime

    parts: list[dict[str, Any]] = [{"text": base_prompt}]
    uploaded_resource_name: str | None = None

    try:
        if len(file_bytes) <= INLINE_LIMIT_BYTES:
            parts.append(
                {
                    "inlineData": {
                        "mimeType": resolved_mime,
                        "data": base64.b64encode(file_bytes).decode("ascii"),
                    }
                }
            )
        else:
            file_uri, uploaded_resource_name = await _upload_to_gemini_files(
                file_bytes, resolved_mime, filename, api_key
            )
            parts.append({"fileData": {"mimeType": resolved_mime, "fileUri": file_uri}})

        markdown = await _call_gemini_generate(parts, model_name, api_key, filename)
        return markdown, resolved_mime
    finally:
        if uploaded_resource_name:
            await _delete_gemini_file(uploaded_resource_name, api_key)


def save_source_file(
    filename: str,
    file_bytes: bytes,
    files_dir: Path = DATASHEET_FILES_DIR,
) -> Path:
    """Save uploaded raw file into datasheet/files/ safely."""
    files_dir.mkdir(parents=True, exist_ok=True)
    out_path = files_dir / sanitize_filename(filename)
    out_path.write_bytes(file_bytes)
    return out_path


def save_markdown_file(
    stem_name: str,
    markdown: str,
    output_dir: Path = DATASHEET_MD_DIR,
) -> Path:
    """Save converted Markdown into datasheet/md_files/<stem>.md safely."""
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_stem = sanitize_output_stem(stem_name)
    out_path = output_dir / f"{safe_stem}.md"
    out_path.write_text(markdown, encoding="utf-8")
    return out_path


async def convert_datasheet_directory(
    filename: str = "",
    overwrite: bool = False,
    instruction: str = "",
) -> dict[str, list[dict[str, Any]]]:
    """Convert one or all files in datasheet/files/ into datasheet/md_files/."""
    DATASHEET_FILES_DIR.mkdir(parents=True, exist_ok=True)
    DATASHEET_MD_DIR.mkdir(parents=True, exist_ok=True)

    if filename.strip():
        safe_name = sanitize_filename(filename)
        target = DATASHEET_FILES_DIR / safe_name
        if not target.exists() or not target.is_file():
            raise FileNotFoundError(f"Không tìm thấy file trong datasheet/files/: {safe_name}")
        targets = [target]
    else:
        targets = sorted(p for p in DATASHEET_FILES_DIR.iterdir() if p.is_file())

    converted: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for src_path in targets:
        md_path = DATASHEET_MD_DIR / f"{sanitize_output_stem(src_path.name)}.md"
        if md_path.exists() and not overwrite:
            skipped.append(
                {
                    "source": f"datasheet/files/{src_path.name}",
                    "md_path": f"datasheet/md_files/{md_path.name}",
                    "reason": "already_exists",
                }
            )
            continue

        markdown, resolved_mime = await convert_bytes_to_markdown(
            file_bytes=src_path.read_bytes(),
            filename=src_path.name,
            instruction=instruction,
        )
        saved = save_markdown_file(src_path.name, markdown)
        converted.append(
            {
                "source": f"datasheet/files/{src_path.name}",
                "mime_type": resolved_mime,
                "md_path": f"datasheet/md_files/{saved.name}",
                "chars": len(markdown),
            }
        )
        logger.info("Converted datasheet/files/%s -> datasheet/md_files/%s", src_path.name, saved.name)

    return {"converted": converted, "skipped": skipped}


@router.post("/to-markdown")
async def convert_uploaded_file_to_markdown(
    file: UploadFile = File(...),
    instruction: str = Form(default=""),
    save: bool = Form(default=True),
    output_name: str = Form(default=""),
) -> dict[str, Any]:
    """Upload a file into datasheet/files/ and convert it to datasheet/md_files/*.md via Gemini."""
    filename = file.filename or "document"
    file_bytes = await file.read()

    try:
        markdown, resolved_mime = await convert_bytes_to_markdown(
            file_bytes=file_bytes,
            filename=filename,
            mime_type=file.content_type,
            instruction=instruction,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Conversion error: {exc}") from exc

    source_rel: str | None = None
    saved_rel: str | None = None
    if save:
        saved_src = save_source_file(filename, file_bytes)
        source_rel = f"datasheet/files/{saved_src.name}"
        target_name = output_name.strip() or saved_src.name
        saved_md = save_markdown_file(target_name, markdown)
        saved_rel = f"datasheet/md_files/{saved_md.name}"
        logger.info("Uploaded %s (%s) -> %s", source_rel, resolved_mime, saved_rel)

    return {
        "filename": filename,
        "mime_type": resolved_mime,
        "source_path": source_rel,
        "saved_path": saved_rel,
        "markdown": markdown,
    }


@router.post("/convert-datasheet")
async def convert_datasheet_files(
    filename: str = Form(default=""),
    overwrite: bool = Form(default=False),
    instruction: str = Form(default=""),
) -> dict[str, Any]:
    """Convert one file (or all files) already placed in datasheet/files/ into datasheet/md_files/."""
    try:
        return await convert_datasheet_directory(
            filename=filename,
            overwrite=overwrite,
            instruction=instruction,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Conversion error: {exc}") from exc


def _list_dir_entries(directory: Path, pattern: str = "*") -> list[dict[str, Any]]:
    if not directory.exists():
        return []
    entries = []
    for path in sorted(p for p in directory.glob(pattern) if p.is_file()):
        stat = path.stat()
        entries.append(
            {
                "name": path.name,
                "size_bytes": stat.st_size,
                "modified_at": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
            }
        )
    return entries


@router.get("/datasheet")
async def list_datasheet_files() -> dict[str, Any]:
    """List raw files in datasheet/files/ and converted Markdown files in datasheet/md_files/."""
    return {
        "files_dir": "datasheet/files",
        "md_dir": "datasheet/md_files",
        "files": _list_dir_entries(DATASHEET_FILES_DIR),
        "md_files": _list_dir_entries(DATASHEET_MD_DIR, "*.md"),
    }


@router.get("/datasheet/md/{filename}")
async def read_datasheet_markdown(filename: str) -> dict[str, str]:
    """Read a converted Markdown file stored in datasheet/md_files/."""
    safe_name = f"{sanitize_output_stem(filename)}.md"
    target = DATASHEET_MD_DIR / safe_name
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Không tìm thấy file: {safe_name}")
    return {"name": safe_name, "markdown": target.read_text(encoding="utf-8")}


@router.delete("/datasheet/md/{filename}")
async def delete_datasheet_markdown(filename: str) -> dict[str, object]:
    """Delete a converted Markdown file from datasheet/md_files/."""
    safe_name = f"{sanitize_output_stem(filename)}.md"
    target = DATASHEET_MD_DIR / safe_name
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Không tìm thấy file: {safe_name}")
    target.unlink()
    return {"name": safe_name, "deleted": True}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert files in datasheet/files/ to datasheet/md_files/ via Gemini API"
    )
    parser.add_argument("--file", default="", help="Specific filename inside datasheet/files/ (default: all)")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing .md files in datasheet/md_files/")
    parser.add_argument("--instruction", default="", help="Extra prompt instruction for Gemini")
    args = parser.parse_args()

    result = asyncio.run(
        convert_datasheet_directory(
            filename=args.file,
            overwrite=args.overwrite,
            instruction=args.instruction,
        )
    )
    print(f"Converted: {len(result['converted'])} | Skipped: {len(result['skipped'])}")
    for item in result["converted"]:
        print(f"  + {item['source']} -> {item['md_path']} ({item['chars']} chars)")
    for item in result["skipped"]:
        print(f"  - {item['source']} (skipped: {item['md_path']} already exists)")


if __name__ == "__main__":
    main()
