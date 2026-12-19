import argparse
from app import turn
from app.query_cache import vector_cache
import asyncio
from collections import Counter, OrderedDict
import json
import logging
import math
import os
from pathlib import Path
import re
from typing import Any
import unicodedata
import time
from app.dialogue import contextual_query  # re-export for existing callers
from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException, Query
import httpx
import numpy as np

load_dotenv()

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/rag", tags=["rag"])

DATASHEET_MD_DIR = Path(__file__).resolve().parents[1] / "datasheet" / "md_files"
DATA_DIR = Path(__file__).resolve().parents[1] / "data"
RAG_CHUNKS_FILE = DATA_DIR / "rag_chunks.json"
RAG_EMBEDDINGS_FILE = DATA_DIR / "rag_embeddings.npy"

DEFAULT_EMBED_MODEL = "gemini-embedding-001"
EMBED_DIM = 768
MAX_CHUNK_CHARS = 1200
EMBED_BATCH_SIZE = 50
MAX_QUERY_CACHE_SIZE = 128

_embed_http_client: httpx.AsyncClient | None = None


def _get_embed_client() -> httpx.AsyncClient:
    """Return a shared keep-alive AsyncClient for Gemini embedding requests."""
    global _embed_http_client
    if _embed_http_client is None or _embed_http_client.is_closed:
        _embed_http_client = httpx.AsyncClient(timeout=60.0)
    return _embed_http_client


def _strip_accents_lower(text: str) -> str:
    """Normalize Vietnamese text to lowercase ASCII for accent-insensitive lexical matching."""
    text = text.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9][a-z0-9._-]*", _strip_accents_lower(text))


INDEX_SCHEMA = 3


def read_manual(path: Path) -> str:
    # Read before universal newline conversion: some files contain CR CR LF.
    data = path.read_bytes().decode("utf-8-sig")
    return re.sub(r"\r+\n", "\n", data).replace("\r", "\n")


def prepare_manual(text: str, source: str) -> str:
    """Apply the same document scope in Full Context and RAG. Preserve the raw files."""
    if source == "AI_CHANNEL_CONFIG_GUIDE.md":
        # The ESP32 implements the transport. Keep configuration, limits and error codes.
        text = re.sub(
            r"(?ms)^## (?:\d+\.\s+)?(?:Lớp vận chuyển|Cấu trúc frame|Biểu diễn cấu hình thành frame|Frame mẫu đã kiểm chứng).*?(?=^## |\Z)",
            "", text,
        )
    # Some converters double-space every row. The parser detects adjacent headers.
    return re.sub(r"(?m)(^\s*\|[^\n]*\|[ \t]*)\n(?:[ \t]*\n)+(?=[ \t]*\|)", r"\1\n", text)


def chunk_markdown(
    text: str,
    source: str,
    max_chars: int = MAX_CHUNK_CHARS,
) -> list[dict[str, str]]:
    """Split Markdown by heading hierarchy and paragraph boundaries into retrieval chunks."""
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    heading_stack: list[tuple[int, str]] = []
    sections: list[tuple[str, list[str]]] = []
    current_heading = source
    current_lines: list[str] = []

    def _flush_section() -> None:
        body = "\n".join(current_lines).strip()
        if body:
            sections.append((current_heading, body.split("\n\n")))

    for line in prepare_manual(text, source).splitlines():
        m = re.match(r"^(#{1,4})\s+(.*\S)\s*$", line)
        if m:
            _flush_section()
            current_lines = []
            level = len(m.group(1))
            title = m.group(2).strip()
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, title))
            current_heading = " > ".join(h[1] for h in heading_stack)
        else:
            current_lines.append(line)

    _flush_section()

    chunks: list[dict[str, str]] = []
    for heading, paragraphs in sections:
        lines = "\n\n".join(paragraphs).splitlines()
        buf = ""

        def emit(body: str, **metadata: str) -> None:
            if body.strip():
                chunks.append(dict(source=source, heading=heading, text=body.strip(), **metadata))

        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if (i + 1 < len(lines) and "|" in line
                    and re.fullmatch(r"\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)+\|?", lines[i+1].strip())):
                emit(buf)
                buf = ""
                header = line + "\n" + lines[i+1].strip()
                table_id = f"{source}:{len(chunks)}"
                channel_table = _strip_accents_lower(line.strip("|").split("|")[0].strip()) in {
                    "ch", "kenh", "channel"
                }
                i += 2
                rows = []
                while i < len(lines) and "|" in lines[i]:
                    if i + 1 < len(lines) and re.fullmatch(r"\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)+\|?", lines[i+1].strip()):
                        break
                    row = lines[i].strip()
                    i += 1
                    # Never split an individual row, even if it exceeds the target size.
                    if rows and (channel_table or len("\n".join([header, *rows, row])) > max_chars):
                        emit("\n".join([header, *rows]), table_id=table_id)
                        rows = []
                    rows.append(row)
                if rows:
                    emit("\n".join([header, *rows]), table_id=table_id)
                continue

            i += 1
            if (line.startswith(">") and buf.strip()) or len(buf) + len(line) + 1 > max_chars:
                emit(buf)
                buf = ""
            # Keep equations and inline code intact.
            while len(line) > max_chars and "=" not in line and "\x60" not in line:
                cut = line.rfind(" ", 0, max_chars)
                cut = cut if cut > 0 else max_chars
                emit(line[:cut])
                line = line[cut:].lstrip()
            buf += line + "\n"
        emit(buf)
    return chunks


_CHANNEL = re.compile(r"\b(?:kenh|ch|channel|ai)\s*0*(\d{1,3})\b")
_PART = re.compile(r"\b(?:p[a-k]\d{1,2}|adc\d+_in\d+|0x[\da-f]+|[a-z]{2,}\d{2,})\b")


def _entities(text: str) -> set[str]:
    norm = _strip_accents_lower(text)
    found = set(_PART.findall(norm))
    found.update(re.findall(r"\b[a-z]+(?:_[a-z0-9]+)+\b", norm))
    found.update("ch" + n for n in _CHANNEL.findall(norm))
    for n in re.findall(r"\b(?:kenh|ch)\s*\d+\s+(?:va|voi)\s+(\d+)\b", norm):
        found.add("ch" + n)
    for start, end in re.findall(r"\bch(\d+)\s*[-–]\s*ch(\d+)\b", norm):
        if 0 <= int(end) - int(start) <= 64:
            found.update(f"ch{i}" for i in range(int(start), int(end)+1))
    return found


def _raw_voltage_reference(chunks: list[dict[str, str]], source: str) -> str:
    """Project the calibration table's raw voltage row, not a physical sensor gain."""
    for c in chunks:
        if c["source"] != source or not c.get("table_id"):
            continue
        lines = c["text"].splitlines()
        headers = [k.strip(" \x60") for k in lines[0].strip("|").split("|")]
        for row in lines[2:]:
            values = [v.strip() for v in row.strip("|").split("|")]
            if not values[0].startswith("Volt thô"):
                continue
            fields = dict(zip(headers, values))
            if "scale_a" in fields and "offset_b" in fields:
                return ('Chỉ khi đo Volt thô, không dùng làm hệ số đổi sang đơn vị vật lý: '
                        f'scale_a="{fields["scale_a"]}", offset_b="{fields["offset_b"]}".')
    return ""


def _channel_number(text: str) -> str:
    lines = text.splitlines()
    header = _strip_accents_lower(lines[0].strip("|").split("|")[0].strip())
    if header in {"ch", "kenh", "channel"}:
        number = lines[2].strip("|").split("|")[0].strip()
        if number.isdigit():
            return number
    return ""


def _index_text(chunk: dict[str, str]) -> str:
    text = chunk["text"]
    number = _channel_number(text) if "table_id" in chunk else ""
    if number:
        text = f"Kênh {number} CH{number}\n{text}"
    return chunk["heading"] + "\n" + text


def _matched_formula(entities: set[str], body: str) -> bool:
    return any(re.search(rf"\b{re.escape(key)}\s*=", body, re.I)
               for key in entities if "_" in key)


def is_listing(query: str) -> bool:
    return bool(re.search(r"\b(liet ke|tat ca|toan bo|danh sach|bao nhieu kenh)\b",
                          _strip_accents_lower(query)))


def _l2_normalize(mat: np.ndarray) -> np.ndarray:
    if mat.size == 0:
        return mat.astype(np.float32)
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1.0, norms)
    return (mat / norms).astype(np.float32)


async def _embed_batch(
    texts: list[str],
    task_type: str,
    api_key: str,
    model_name: str = DEFAULT_EMBED_MODEL,
) -> np.ndarray:
    """Embed texts via Gemini batchEmbedContents and return L2-normalized float32 vectors."""
    if not texts:
        return np.zeros((0, EMBED_DIM), dtype=np.float32)

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:batchEmbedContents"
    all_vectors: list[list[float]] = []
    client = _get_embed_client()

    for start in range(0, len(texts), EMBED_BATCH_SIZE):
        batch = texts[start : start + EMBED_BATCH_SIZE]
        payload = {
            "requests": [
                {
                    "model": f"models/{model_name}",
                    "content": {"parts": [{"text": text}]},
                    "taskType": task_type,
                    "outputDimensionality": EMBED_DIM,
                }
                for text in batch
            ]
        }
        resp: httpx.Response | None = None
        for attempt in range(3):
            resp = await turn.post(
                client, url, kind="embedding", model=model_name,
                headers={"x-goog-api-key": api_key},
                json=payload,
            )
            if resp.status_code in (429, 503) and attempt < 2:
                wait_s = 1.5 * (attempt + 1)
                logger.warning(
                    "Gemini embedding returned %d; retrying in %.1fs",
                    resp.status_code,
                    wait_s,
                )
                await asyncio.sleep(wait_s)
                continue
            if resp.is_error:
                raise RuntimeError(
                    f"Gemini embedding error ({resp.status_code}): {resp.text[:300]}"
                )
            break

        assert resp is not None
        embeddings = resp.json().get("embeddings", [])
        if len(embeddings) != len(batch):
            raise RuntimeError(
                f"Expected {len(batch)} embeddings, got {len(embeddings)}"
            )
        for item in embeddings:
            all_vectors.append(item["values"])

    return _l2_normalize(np.asarray(all_vectors, dtype=np.float32))


def _lexical_scores(query: str, chunks: list[dict[str, str]]) -> np.ndarray:
    """Compute IDF-weighted token overlap normalized to [0.0, 1.0]."""
    if not chunks:
        return np.zeros(0, dtype=np.float32)

    def terms(text: str) -> set[str]:
        tokens = _tokenize(text)
        return set(tokens) | {f"{a} {b}" for a, b in zip(tokens, tokens[1:])}

    q_tokens = terms(query)
    # Ignore conversational filler without dropping technical terms like "điện".
    q_tokens -= {"toi", "cho", "la", "gi", "va", "bao", "nhieu", "nao", "co", "hay", "khong", "thi"}
    if not q_tokens:
        return np.zeros(len(chunks), dtype=np.float32)

    doc_tokens_list = [
        terms(_index_text(c))
        for c in chunks
    ]
    n_docs = len(chunks)
    df: Counter[str] = Counter()
    for doc_tokens in doc_tokens_list:
        for tok in q_tokens:
            if tok in doc_tokens:
                df[tok] += 1

    idf = {
        tok: math.log((n_docs + 1.0) / (df[tok] + 1.0)) + 1.0
        for tok in q_tokens
    }
    # Query phrases absent from the entire corpus cannot distinguish documents.
    idf = {k: v for k, v in idf.items() if df[k] or " " not in k}
    max_possible = sum(idf.values()) or 1.0

    scores = np.zeros(n_docs, dtype=np.float32)
    for i, doc_tokens in enumerate(doc_tokens_list):
        matched = sum(idf[tok] for tok in q_tokens if tok in doc_tokens)
        scores[i] = matched / max_possible
    return scores


class RAGStore:
    """Persistent Hybrid RAG store (Gemini dense embeddings + lexical match) over datasheet/md_files."""

    def __init__(
        self,
        md_dir: Path = DATASHEET_MD_DIR,
        chunks_file: Path = RAG_CHUNKS_FILE,
        embeddings_file: Path = RAG_EMBEDDINGS_FILE,
    ) -> None:
        self.md_dir = md_dir
        self.chunks_file = chunks_file
        self.embeddings_file = embeddings_file
        self._lock = asyncio.Lock()
        self._loaded = False
        self._retry_after = 0.0
        self._model = None
        self.query_file = chunks_file.with_suffix(".queries.sqlite3")
        self._files_meta: dict[str, dict[str, int]] = {}
        self._chunks: list[dict[str, str]] = []
        self._embeddings: np.ndarray = np.zeros((0, EMBED_DIM), dtype=np.float32)
        self._query_cache: OrderedDict[tuple[str, str], np.ndarray] = OrderedDict()

    def _scan_md_files(self) -> dict[str, dict[str, int]]:
        if not self.md_dir.exists():
            return {}
        meta: dict[str, dict[str, int]] = {}
        for path in sorted(self.md_dir.glob("*.md")):
            if path.is_file():
                st = path.stat()
                meta[path.name] = {"size": st.st_size, "mtime": st.st_mtime_ns}
        return meta

    def _load_from_disk(self) -> bool:
        if not self.chunks_file.exists() or not self.embeddings_file.exists():
            return False
        try:
            data = json.loads(self.chunks_file.read_text(encoding="utf-8"))
            if data.get("schema") != INDEX_SCHEMA or data.get("model") != os.getenv("GEMINI_EMBED_MODEL", DEFAULT_EMBED_MODEL).strip():
                return False
            embeddings = np.load(self.embeddings_file)
            chunks = data.get("chunks", [])
            files_meta = data.get("files", {})
            if embeddings.shape != (len(chunks), EMBED_DIM) or not np.isfinite(embeddings).all():
                return False
            self._chunks = chunks
            self._files_meta = files_meta
            self._embeddings = _l2_normalize(embeddings)
            self._model = data["model"]
            self._loaded = True
            return True
        except Exception as exc:
            logger.warning("Could not load RAG cache from disk: %s", exc)
            return False

    def _save_to_disk(self) -> None:
        self.chunks_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_chunks = self.chunks_file.with_suffix(".tmp")
        tmp_chunks.write_text(
            json.dumps(
                {"schema": INDEX_SCHEMA, "model": self._model,
                 "files": self._files_meta, "chunks": self._chunks},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        tmp_chunks.replace(self.chunks_file)

        tmp_emb = self.embeddings_file.with_name(f"{self.embeddings_file.stem}.tmp.npy")
        np.save(tmp_emb, self._embeddings)
        tmp_emb.replace(self.embeddings_file)

    async def ensure_indexed(self, force: bool = False) -> dict[str, Any]:
        """Build or load the vector index from datasheet/md_files/*.md."""
        async with self._lock:
            current_meta = self._scan_md_files()
            model_name = os.getenv("GEMINI_EMBED_MODEL", DEFAULT_EMBED_MODEL).strip()
            if not force:
                if not self._loaded:
                    self._load_from_disk()
                retry = (self._chunks and not self._embeddings.size
                         and os.getenv("GEMINI_API_KEY", "").strip()
                         and time.monotonic() >= self._retry_after)
                if self._loaded and self._files_meta == current_meta and self._model == model_name and not retry:
                    return {
                        "status": "cached",
                        "files": len(self._files_meta),
                        "chunks": len(self._chunks),
                    }

            all_chunks: list[dict[str, str]] = []
            for filename in sorted(current_meta):
                md_path = self.md_dir / filename
                text = read_manual(md_path)
                all_chunks.extend(chunk_markdown(text, source=filename))

            if not all_chunks:
                self._model = model_name
                self._query_cache.clear()
                self._chunks = []
                self._files_meta = current_meta
                self._embeddings = np.zeros((0, EMBED_DIM), dtype=np.float32)
                self._loaded = True
                self._save_to_disk()
                return {"status": "empty", "files": 0, "chunks": 0}

            api_key = os.getenv("GEMINI_API_KEY", "").strip()
            if not api_key and force:
                raise ValueError("Chưa cấu hình GEMINI_API_KEY để tạo embedding RAG.")

            embed_inputs = [
                _index_text(c) for c in all_chunks
            ]
            try:
                embeddings = await _embed_batch(
                    embed_inputs, task_type="RETRIEVAL_DOCUMENT",
                    api_key=api_key, model_name=model_name,
                ) if api_key else None
            except (httpx.HTTPError, RuntimeError, ValueError) as exc:
                if force:
                    raise
                logger.warning("Document embedding unavailable, using lexical search: %s", exc)
                embeddings = None
            if embeddings is not None and (embeddings.shape != (len(all_chunks), EMBED_DIM)
                                           or not np.isfinite(embeddings).all()):
                raise ValueError("Invalid document embeddings")
            self._model = model_name
            if embeddings is None:
                # Keep the existing disk cache intact. A forced reindex can retry immediately.
                self._chunks = all_chunks
                self._files_meta = current_meta
                self._embeddings = np.zeros((0, EMBED_DIM), dtype=np.float32)
                self._loaded = True
                self._query_cache.clear()
                self._retry_after = time.monotonic() + 60 if api_key else 0.0
                return {"status": "lexical", "files": len(current_meta), "chunks": len(all_chunks)}

            self._chunks = all_chunks
            self._files_meta = current_meta
            self._embeddings = embeddings
            self._query_cache.clear()
            self._loaded = True
            self._save_to_disk()

            logger.info(
                "RAG indexed %d chunks from %d Markdown file(s)",
                len(self._chunks),
                len(self._files_meta),
            )
            return {
                "status": "reindexed",
                "files": len(self._files_meta),
                "chunks": len(self._chunks),
            }

    async def max_lexical_score(self, query: str) -> float:
        """Compute max CPU lexical overlap score without calling any remote API."""
        if not query.strip():
            return 0.0
        await self.ensure_indexed(force=False)
        if not self._chunks:
            return 0.0
        scores = _lexical_scores(query, self._chunks)
        return float(scores.max()) if scores.size else 0.0

    async def search(
        self,
        query: str,
        top_k: int = 6,
        min_score: float = 0.25,
    ) -> list[dict[str, Any]]:
        """Retrieve top_k relevant chunks using hybrid dense + lexical similarity."""
        if not query.strip() or top_k <= 0:
            return []

        # A turn may contain two different queries. Never reuse the first
        # query's cache status if dense retrieval is unavailable on the second.
        turn.mark(query_cache=None, retrieval_mode="empty")
        await self.ensure_indexed(force=False)
        if not self._chunks:
            return []

        chunks = self._chunks
        embeddings = self._embeddings
        with turn.measure("lexical_ms"):
            lex_scores = _lexical_scores(query, chunks)
        dense_scores: np.ndarray | None = None

        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if api_key and embeddings.shape[0] == len(chunks):
            try:
                model_name = os.getenv("GEMINI_EMBED_MODEL", DEFAULT_EMBED_MODEL).strip()
                cache_key = (model_name, query.strip().lower())
                enabled = os.getenv("RAG_DISK_CACHE", "true").lower() not in {"0","false","off","no"}
                # Never persist a query from an unindexed or mock-only store.
                disk = enabled and self.chunks_file.is_file()
                signature = json.dumps(self._files_meta, sort_keys=True)
                disk_key = (model_name + ":" + signature, cache_key[1])
                vec = self._query_cache.get(cache_key)
                source = "memory"
                if vec is None and disk:
                    source = "disk"
                    vec = await asyncio.to_thread(vector_cache, self.query_file, disk_key, EMBED_DIM, MAX_QUERY_CACHE_SIZE)
                if vec is None:
                    source = "miss"
                    q_vec = await _embed_batch(
                        [query], task_type="RETRIEVAL_QUERY", api_key=api_key, model_name=model_name,
                    )
                    if q_vec.shape != (1, EMBED_DIM) or not np.isfinite(q_vec).all():
                        raise ValueError("Invalid query embedding")
                    vec = q_vec[0]
                    if disk:
                        await asyncio.to_thread(vector_cache, self.query_file, disk_key, EMBED_DIM, MAX_QUERY_CACHE_SIZE, vec)
                self._query_cache[cache_key] = vec
                self._query_cache.move_to_end(cache_key)
                if len(self._query_cache) > MAX_QUERY_CACHE_SIZE:
                    self._query_cache.popitem(last=False)
                turn.mark(query_cache=source)
                with turn.measure("dense_ms"):
                    dense_scores = embeddings @ vec
            except Exception as exc:
                logger.warning("Dense embedding lookup failed; using lexical fallback: %s", exc)

        turn.mark(retrieval_mode="hybrid" if dense_scores is not None else "lexical")
        ranking_start = time.perf_counter()
        if dense_scores is not None:
            combined = 0.75 * np.clip(dense_scores, 0.0, 1.0) + 0.25 * lex_scores
        else:
            combined = lex_scores

        entities = _entities(query)
        listing = is_listing(query)
        norm = _strip_accents_lower(query)
        # A wiring request without a channel needs an available input, not an
        # arbitrary built-in sensor with matching vocabulary.
        external_input = (
            not any(e.startswith("ch") for e in entities)
            and re.search(r"\b(analog|adc|tuong tu)\b", norm)
            and re.search(r"\b(ket noi|dau noi|cam bien ngoai|chan trong)\b", norm)
        )
        for idx, chunk in enumerate(chunks):
            boost = 0.0
            if entities:
                matched = entities & _entities(_index_text(chunk))
                boost = 0.35 * len(matched) / len(entities)
                if any(key.startswith("0x") or ("_" in key and key.upper() in chunk["text"])
                       for key in matched):
                    boost = max(boost, 0.7)
            if "cong thuc" in norm and re.search(r"\b\w+\s*=\s*[^,\n]*[/×]", chunk["text"]):
                boost = max(boost, 0.65 if _matched_formula(entities, chunk["text"]) else 0.15)
            if external_input and re.search(r"\b(cong trong|cong mo rong)\b", _strip_accents_lower(chunk["text"])):
                boost = max(boost, 0.65)
            if chunk.get("table_id"):
                channel = _channel_number(chunk["text"])
                if channel and f"ch{channel}" in entities:
                    boost = max(boost, 0.8)
                if listing and channel and re.search(r"\bkenh\b", norm):
                    boost = max(boost, 0.85)
            combined[idx] += boost * (1 - combined[idx])

        expanded: set[str] = set()
        top_indices = np.argsort(-combined, kind="stable")
        results: list[dict[str, Any]] = []
        for idx in top_indices:
            score = float(combined[idx])
            if score < min_score:
                continue
            chunk = chunks[int(idx)]
            body = chunk["text"]
            table = chunk.get("table_id")
            if table and listing:
                if table in expanded:
                    continue
                expanded.add(table)
                rows = [c["text"].splitlines()[2:] for c in chunks if c.get("table_id") == table]
                body = "\n".join(body.splitlines()[:2] + [row for part in rows for row in part])
            results.append(
                {
                    "score": round(score, 4),
                    "source": chunk["source"],
                    "heading": chunk["heading"],
                    "text": body,
                }
            )
            if len(results) >= top_k:
                break

        # Section notes qualify readings in a table, even if their lexical score is low.
        channels = {e for e in entities if e.startswith("ch")}
        for item in results:
            if not item["text"].startswith("|") or not channels:
                continue
            notes = [c["text"] for c in chunks if not c.get("table_id")
                     and c["source"] == item["source"] and c["heading"] == item["heading"]
                     and c["text"].startswith(">") and _entities(c["text"]) & channels]
            for note in notes:
                if not any(note in r["text"] for r in results):
                    item["text"] += "\n\n" + note
                if "Volt" in note and "op-amp" in note.lower():
                    raw = _raw_voltage_reference(chunks, item["source"])
                    if raw and raw not in item["text"]:
                        item["text"] += "\n\n" + raw
        turn.mark(ranking_ms=round(1000 * (time.perf_counter()-ranking_start), 3))
        return results

    async def retrieve(self, query: str) -> tuple[list[dict[str, Any]], str]:
        """Share ranking and context limits between production and evaluation."""
        listing = is_listing(query)
        hits = await self.search(query, top_k=10 if listing else 6)
        with turn.measure("context_ms"):
            context = self.format_context(hits, max_total_chars=12000 if listing else 6000)
        turn.mark(retrieved=len(hits), context_chars=len(context))
        return hits, context

    @staticmethod
    def format_context(
        results: list[dict[str, Any]],
        max_total_chars: int = 6000,
    ) -> str:
        """Format retrieved chunks concisely for LLM prompt grounding."""
        blocks: list[str] = []
        total = 0
        for item in results:
            block = f"[{item['source']} | {item['heading']}]\n{item['text']}"
            if total + len(block) + (7 if blocks else 0) > max_total_chars:
                continue
            if blocks:
                total += 7
            blocks.append(block)
            total += len(block)
        return "\n\n---\n\n".join(blocks)


rag_store = RAGStore()


def get_rag_runtime_status() -> dict[str, Any]:
    """Return local RAG index metadata without making external API calls."""
    if not rag_store._loaded:
        rag_store._load_from_disk()
    return {
        "loaded": rag_store._loaded,
        "chunk_count": len(rag_store._chunks),
        "indexed_files": list(rag_store._files_meta.keys()),
        "query_cache_size": len(rag_store._query_cache),
        "embedding_model": rag_store._model,
        "dense_ready": bool(rag_store._embeddings.size),
        "disk_cache_enabled": os.getenv("RAG_DISK_CACHE", "true").lower() not in {"0", "false", "off", "no"},
    }


async def close_embed_client() -> None:
    """Close shared RAG embedding AsyncClient during server shutdown."""
    global _embed_http_client
    if _embed_http_client is not None and not _embed_http_client.is_closed:
        await _embed_http_client.aclose()
    _embed_http_client = None


@router.post("/reindex")
async def reindex_rag() -> dict[str, Any]:
    """Rebuild the RAG vector index from all Markdown files in datasheet/md_files/."""
    try:
        return await rag_store.ensure_indexed(force=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"RAG reindex error: {exc}") from exc


@router.get("/search")
async def search_rag(
    q: str = Query(..., min_length=1),
    top_k: int = Query(default=6, ge=1, le=10),
) -> dict[str, Any]:
    """Query the RAG index and return matching document excerpts."""
    try:
        results = await rag_store.search(q, top_k=top_k)
        return {"query": q, "results": results}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"RAG search error: {exc}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description="Build or query the myserver Hybrid RAG store")
    parser.add_argument("--reindex", action="store_true", help="Force rebuild index from datasheet/md_files/")
    parser.add_argument("--query", default="", help="Optional test query to retrieve top chunks")
    parser.add_argument("--top-k", type=int, default=6, help="Number of chunks to return")
    args = parser.parse_args()

    async def _run() -> None:
        info = await rag_store.ensure_indexed(force=args.reindex)
        print(f"RAG Index: {info}")
        if args.query:
            results = await rag_store.search(args.query, top_k=args.top_k)
            print(f"Query: {args.query!r} -> {len(results)} hit(s)")
            for i, hit in enumerate(results, start=1):
                preview = hit["text"].replace("\n", " ")[:120]
                print(f"  [{i}] score={hit['score']} | {hit['heading']} | {preview}...")

    asyncio.run(_run())


if __name__ == "__main__":
    main()
