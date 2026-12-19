"""Small persistent cache of vectors only. Keys are digests, not raw user text."""
from contextlib import closing
import hashlib
import logging
from pathlib import Path
import sqlite3
import time

import numpy as np


def vector_cache(path: Path, key: tuple[str, str], dimension: int, limit: int,
                 vector: np.ndarray | None = None) -> np.ndarray | None:
    if vector is None and not path.exists():
        return None
    digest = hashlib.sha256(f"RETRIEVAL_QUERY:{dimension}:{key[0]}:{key[1]}".encode()).digest()
    try:
        with closing(sqlite3.connect(path, timeout=0.1)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS vectors (k BLOB PRIMARY KEY, v BLOB, used INTEGER)")
            if vector is None:
                row = db.execute("SELECT v FROM vectors WHERE k=?", (digest,)).fetchone()
                if not row:
                    return None
                vector = np.frombuffer(row[0], dtype="<f4")
                if vector.shape != (dimension,) or not np.isfinite(vector).all():
                    return None
                db.execute("UPDATE vectors SET used=? WHERE k=?", (time.time_ns(), digest))
                return vector
            db.execute("INSERT OR REPLACE INTO vectors VALUES(?,?,?)",
                       (digest, vector.astype("<f4").tobytes(), time.time_ns()))
            db.execute("DELETE FROM vectors WHERE k NOT IN (SELECT k FROM vectors ORDER BY used DESC LIMIT ?)",
                       (limit,))
    except (sqlite3.Error, ValueError, TypeError, OSError) as exc:
        logging.getLogger(__name__).warning("Query cache unavailable: %s", type(exc).__name__)
    return None
