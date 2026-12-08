import argparse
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


def chunk_markdown(
    text: str,
    source: str,
    max_chars: int = MAX_CHUNK_CHARS,
) -> list[dict[str, str]]:
    """Split Markdown by heading hierarchy and paragraph boundaries into retrieval chunks."""
    heading_stack: list[tuple[int, str]] = []
    sections: list[tuple[str, list[str]]] = []
    current_heading = source
    current_lines: list[str] = []

    def _flush_section() -> None:
        body = "\n".join(current_lines).strip()
        if body:
            sections.append((current_heading, body.split("\n\n")))

    for line in text.splitlines():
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
        buf: list[str] = []
        buf_len = 0
        for para in paragraphs:
            para = para.strip()
            if not para:
                continue
            if len(para) > max_chars:
                if buf:
                    chunks.append(
                        {"source": source, "heading": heading, "text": "\n\n".join(buf)}
                    )
                    buf, buf_len = [], 0
                for off in range(0, len(para), max_chars):
                    chunks.append(
                        {
                            "source": source,
                            "heading": heading,
                            "text": para[off : off + max_chars],
                        }
                    )
                continue

            added = len(para) + (2 if buf else 0)
            if buf_len + added > max_chars and buf:
                chunks.append(
                    {"source": source, "heading": heading, "text": "\n\n".join(buf)}
                )
                buf = [para]
                buf_len = len(para)
            else:
                buf.append(para)
                buf_len += added

        if buf:
            chunks.append(
                {"source": source, "heading": heading, "text": "\n\n".join(buf)}
            )

    return chunks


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
            resp = await client.post(
                url,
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

    q_tokens = set(_tokenize(query))
    if not q_tokens:
        return np.zeros(len(chunks), dtype=np.float32)

    doc_tokens_list = [
        set(_tokenize(f"{c.get('heading', '')} {c.get('text', '')}"))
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
            embeddings = np.load(self.embeddings_file)
            chunks = data.get("chunks", [])
            files_meta = data.get("files", {})
            if len(chunks) != embeddings.shape[0]:
                return False
            self._chunks = chunks
            self._files_meta = files_meta
            self._embeddings = _l2_normalize(embeddings)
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
                {"files": self._files_meta, "chunks": self._chunks},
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
            if not force:
                if not self._loaded:
                    self._load_from_disk()
                if self._loaded and self._files_meta == current_meta:
                    return {
                        "status": "cached",
                        "files": len(self._files_meta),
                        "chunks": len(self._chunks),
                    }

            all_chunks: list[dict[str, str]] = []
            for filename in sorted(current_meta):
                md_path = self.md_dir / filename
                text = md_path.read_text(encoding="utf-8")
                all_chunks.extend(chunk_markdown(text, source=filename))

            if not all_chunks:
                self._chunks = []
                self._files_meta = current_meta
                self._embeddings = np.zeros((0, EMBED_DIM), dtype=np.float32)
                self._loaded = True
                self._save_to_disk()
                return {"status": "empty", "files": 0, "chunks": 0}

            api_key = os.getenv("GEMINI_API_KEY", "").strip()
            if not api_key:
                raise ValueError("Chưa cấu hình GEMINI_API_KEY để tạo embedding RAG.")

            model_name = os.getenv("GEMINI_EMBED_MODEL", DEFAULT_EMBED_MODEL).strip()
            embed_inputs = [
                f"{c['heading']}\n{c['text']}" for c in all_chunks
            ]
            embeddings = await _embed_batch(
                embed_inputs,
                task_type="RETRIEVAL_DOCUMENT",
                api_key=api_key,
                model_name=model_name,
            )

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
        top_k: int = 4,
        min_score: float = 0.25,
    ) -> list[dict[str, Any]]:
        """Retrieve top_k relevant chunks using hybrid dense + lexical similarity."""
        if not query.strip():
            return []

        await self.ensure_indexed(force=False)
        if not self._chunks:
            return []

        lex_scores = _lexical_scores(query, self._chunks)
        dense_scores: np.ndarray | None = None

        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if api_key and self._embeddings.shape[0] == len(self._chunks):
            try:
                model_name = os.getenv("GEMINI_EMBED_MODEL", DEFAULT_EMBED_MODEL).strip()
                cache_key = (model_name, query.strip().lower())
                cached_vec = self._query_cache.get(cache_key)
                if cached_vec is not None:
                    self._query_cache.move_to_end(cache_key)
                    dense_scores = self._embeddings @ cached_vec
                else:
                    q_vec = await _embed_batch(
                        [query],
                        task_type="RETRIEVAL_QUERY",
                        api_key=api_key,
                        model_name=model_name,
                    )
                    if q_vec.shape[0] == 1:
                        self._query_cache[cache_key] = q_vec[0]
                        if len(self._query_cache) > MAX_QUERY_CACHE_SIZE:
                            self._query_cache.popitem(last=False)
                        dense_scores = self._embeddings @ q_vec[0]
            except Exception as exc:
                logger.warning("Dense embedding lookup failed; using lexical fallback: %s", exc)

        if dense_scores is not None:
            combined = 0.75 * np.clip(dense_scores, 0.0, 1.0) + 0.25 * lex_scores
        else:
            combined = lex_scores

        top_indices = np.argsort(combined)[::-1][:top_k]
        results: list[dict[str, Any]] = []
        for idx in top_indices:
            score = float(combined[idx])
            if score < min_score:
                continue
            chunk = self._chunks[int(idx)]
            results.append(
                {
                    "score": round(score, 4),
                    "source": chunk["source"],
                    "heading": chunk["heading"],
                    "text": chunk["text"],
                }
            )
        return results

    @staticmethod
    def format_context(
        results: list[dict[str, Any]],
        max_total_chars: int = 3600,
    ) -> str:
        """Format retrieved chunks concisely for LLM prompt grounding."""
        blocks: list[str] = []
        total = 0
        for item in results:
            block = f"[{item['source']} | {item['heading']}]\n{item['text']}"
            if blocks and total + len(block) > max_total_chars:
                break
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
    top_k: int = Query(default=4, ge=1, le=10),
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
    parser.add_argument("--top-k", type=int, default=4, help="Number of chunks to return")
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
