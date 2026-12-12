"""Retrieval over official source documents (DGFT, CBIC/Gazette, APEDA) with page-level citations.

Pipeline: manifest -> PDF text per page (PyMuPDF; RapidOCR for scanned pages) -> overlapping chunks with
document/page metadata -> two indexes:
  * SQLite FTS5 (BM25) for exact terms such as tariff codes and notification numbers;
  * sparse TF-IDF vectors (scikit-learn, word 1-2 grams) for wording-level similarity.
Results from both are merged with reciprocal-rank fusion. No neural embedding model is used; the
vectors are TF-IDF, and this module says so in its status output.

The index is a derived, rebuildable SQLite file in STORAGE_DIR, separate from the application database,
so it works the same whether the app runs on SQLite or PostgreSQL.

Citation checking: `verify(doc_id, page, tokens)` confirms that every token appears on the cited page of
the indexed official text (whitespace- and case-insensitive). Verification is computed from the
documents at run time; it is never a stored flag.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import threading
from functools import lru_cache
from pathlib import Path

from ..core.config import get_settings

log = logging.getLogger(__name__)
SRC = Path(__file__).resolve().parents[1] / "knowledge" / "sources"
INDEX_VERSION = "3"
CHUNK, OVERLAP = 1200, 200
_lock = threading.Lock()
_state: dict = {"status": "not_built", "error": None}


def manifest() -> dict:
    with open(SRC / "manifest.json", encoding="utf-8") as fh:
        return json.load(fh)


def _docs() -> dict[str, dict]:
    return {d["id"]: d for d in manifest()["documents"]}


def _db_path() -> Path:
    p = Path(get_settings().storage_dir)
    p.mkdir(parents=True, exist_ok=True)
    return p / "sources_index.sqlite"


def _connect() -> sqlite3.Connection:
    con = sqlite3.connect(_db_path(), check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def _fingerprint() -> str:
    h = hashlib.sha256(INDEX_VERSION.encode())
    for d in manifest()["documents"]:
        f = SRC / d["file"]
        h.update(d["id"].encode())
        if f.exists():
            h.update(hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


# ---------------------------------------------------------------- extraction

def _ocr_page(page) -> str:
    import numpy as np

    pix = page.get_pixmap(dpi=200)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w, pix.n)[:, :, :3]
    res, _ = _ocr()(img)
    return "\n".join(r[1] for r in res or [])


@lru_cache
def _ocr():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


@lru_cache
def _saved_ocr() -> dict:
    """Text already read from the scanned pages. OCR output varies between machines, so it is kept in the repository and used
    only while the PDF's SHA-256 is unchanged; a replaced PDF is read again."""
    f = SRC / "ocr_text.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def extract_pages(path: Path, force_ocr: bool = False) -> list[tuple[int, str, str]]:
    """[(page_no starting at 1, text, method)] - 'text' layer, 'ocr' for scanned pages, or 'text+ocr' when the
    manifest marks the embedded text layer as unreliable (both are kept, so citations can match either)."""
    import fitz

    out = []
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    saved = next((d["pages"] for d in _saved_ocr().values() if d["sha256"] == digest), {})
    with fitz.open(path) as doc:
        for i, page in enumerate(doc):
            if hit := saved.get(str(i + 1)):
                out.append((i + 1, hit["text"], hit["method"]))
                continue
            text = page.get_text()
            method = "text"
            if force_ocr and get_settings().ocr_enabled:
                try:
                    text, method = text + "\n[OCR]\n" + _ocr_page(page), "text+ocr"
                except Exception as exc:
                    log.warning("OCR failed for %s p%s: %s", path.name, i + 1, exc)
            elif len(text.strip()) < 80 and get_settings().ocr_enabled:
                try:
                    text, method = _ocr_page(page), "ocr"
                except Exception as exc:  # OCR is best effort; the page is still listed
                    log.warning("OCR failed for %s p%s: %s", path.name, i + 1, exc)
            out.append((i + 1, text, method))
    return out


def chunk(text: str, size: int = CHUNK, overlap: int = OVERLAP) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) <= size:
        return [text] if text else []
    out, start = [], 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):  # prefer to break on a line boundary
            nl = text.rfind("\n", start + size // 2, end)
            end = nl if nl > 0 else end
        out.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [c for c in out if c]


# ---------------------------------------------------------------- index

def build_index(force: bool = False) -> dict:
    """(Re)build the index when the manifest or any source file changed. Safe to call repeatedly."""
    with _lock:
        fp = _fingerprint()
        con = _connect()
        try:
            con.executescript(
                "CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);"
                "CREATE TABLE IF NOT EXISTS pages(doc_id TEXT, page INTEGER, method TEXT, text TEXT, PRIMARY KEY(doc_id, page));"
                "CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, doc_id TEXT, page INTEGER, idx INTEGER, text TEXT);"
                "CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, content='chunks', content_rowid='id', tokenize='unicode61');"
            )
            row = con.execute("SELECT v FROM meta WHERE k='fingerprint'").fetchone()
            if row and row["v"] == fp and not force:
                _state.update(status="ready", error=None)
                return status()
            _state.update(status="building", error=None)
            con.executescript("DELETE FROM pages; DELETE FROM chunks; INSERT INTO chunks_fts(chunks_fts) VALUES('delete-all');")
            for d in manifest()["documents"]:
                f = SRC / d["file"]
                if not f.exists():
                    log.warning("source file missing: %s", f)
                    continue
                for page, text, method in extract_pages(f, force_ocr=d.get("ocr") == "always"):
                    con.execute("INSERT INTO pages VALUES (?,?,?,?)", (d["id"], page, method, text))
                    for j, c in enumerate(chunk(text)):
                        cur = con.execute("INSERT INTO chunks(doc_id, page, idx, text) VALUES (?,?,?,?)", (d["id"], page, j, c))
                        con.execute("INSERT INTO chunks_fts(rowid, text) VALUES (?,?)", (cur.lastrowid, c))
            con.execute("INSERT OR REPLACE INTO meta VALUES ('fingerprint', ?)", (fp,))
            con.commit()
            _vectors.cache_clear()
            _page_text.cache_clear()
            _state.update(status="ready", error=None)
        except Exception as exc:
            _state.update(status="error", error=str(exc))
            log.exception("source index build failed")
            raise
        finally:
            con.close()
    return status()


def build_in_background() -> None:
    def run():
        try:
            build_index()
            _vectors()  # warm the TF-IDF matrix so the first query is fast
        except Exception:
            pass
    threading.Thread(target=run, name="source-index", daemon=True).start()


def ensure_index() -> None:
    if _state["status"] != "ready":
        build_index()


def status() -> dict:
    out = {"status": _state["status"], "error": _state["error"], "retrieval": "SQLite FTS5 BM25 + TF-IDF vectors (scikit-learn), reciprocal-rank fusion",
           "embeddings": "sparse TF-IDF; no neural embedding model is used"}
    if _db_path().exists():
        con = _connect()
        try:
            out["pages"] = con.execute("SELECT COUNT(*) FROM pages").fetchone()[0]
            out["chunks"] = con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            out["ocr_pages"] = con.execute("SELECT COUNT(*) FROM pages WHERE method IN ('ocr','text+ocr')").fetchone()[0]
        except sqlite3.OperationalError:
            pass
        finally:
            con.close()
    return out


@lru_cache
def _vectors():
    from sklearn.feature_extraction.text import TfidfVectorizer

    con = _connect()
    rows = con.execute("SELECT id, text FROM chunks ORDER BY id").fetchall()
    con.close()
    ids = [r["id"] for r in rows]
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1, token_pattern=r"(?u)\b[\w.%]+\b")
    mat = vec.fit_transform([r["text"] for r in rows]) if rows else None
    return ids, vec, mat


@lru_cache(maxsize=4096)
def _page_text(doc_id: str, page: int) -> str | None:
    con = _connect()
    try:
        r = con.execute("SELECT text FROM pages WHERE doc_id=? AND page=?", (doc_id, page)).fetchone()
    finally:
        con.close()
    return r["text"] if r else None


def _fts_query(q: str) -> str:
    terms = [t for t in re.findall(r"[\w.%]+", q) if len(t) > 1]
    return " OR ".join(f'"{t}"' for t in terms)


def _citation(doc_id: str, page: int) -> dict:
    d = _docs().get(doc_id, {})
    return {"doc_id": doc_id, "title": d.get("title"), "authority": d.get("authority"), "page": page, "url": d.get("url"),
            "publication_date": d.get("publication_date"), "effective_date": d.get("effective_date"), "file": d.get("file")}


def search(q: str, k: int = 8, doc_id: str | None = None) -> list[dict]:
    """Hybrid retrieval. Every hit carries its document, page and source URL."""
    ensure_index()
    con = _connect()
    ranks: dict[int, float] = {}
    try:
        fq = _fts_query(q)
        if fq:
            sql = "SELECT c.id FROM chunks_fts f JOIN chunks c ON c.id=f.rowid WHERE chunks_fts MATCH ?"
            args: list = [fq]
            if doc_id:
                sql += " AND c.doc_id=?"
                args.append(doc_id)
            for r, row in enumerate(con.execute(sql + " ORDER BY bm25(chunks_fts) LIMIT 50", args)):
                ranks[row["id"]] = ranks.get(row["id"], 0) + 1 / (60 + r)
        ids, vec, mat = _vectors()
        if mat is not None:
            sims = (mat @ vec.transform([q]).T).toarray().ravel()
            order = sims.argsort()[::-1][:50]
            allowed = None
            if doc_id:
                allowed = {r["id"] for r in con.execute("SELECT id FROM chunks WHERE doc_id=?", (doc_id,))}
            r = 0
            for i in order:
                if sims[i] <= 0:
                    break
                cid = ids[i]
                if allowed is not None and cid not in allowed:
                    continue
                ranks[cid] = ranks.get(cid, 0) + 1 / (60 + r)
                r += 1
        top = sorted(ranks.items(), key=lambda kv: -kv[1])[:k]
        out = []
        for cid, score in top:
            row = con.execute("SELECT doc_id, page, text FROM chunks WHERE id=?", (cid,)).fetchone()
            out.append(dict(_citation(row["doc_id"], row["page"]), score=round(score, 4), snippet=_snippet(row["text"], q)))
        return out
    finally:
        con.close()


def _snippet(text: str, q: str, width: int = 320) -> str:
    flat = re.sub(r"\s+", " ", text)
    terms = [t for t in re.findall(r"[\w.%]+", q.lower()) if len(t) > 2]
    pos = min((flat.lower().find(t) for t in terms if t in flat.lower()), default=0)
    start = max(0, pos - width // 3)
    return ("…" if start else "") + flat[start:start + width] + ("…" if start + width < len(flat) else "")


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def _in_sequence(flat: str, tokens: list[str], window: int) -> bool:
    """True when the tokens occur in this order, each within `window` characters of the previous one."""
    first = _norm(tokens[0])
    start = flat.find(first)
    while start >= 0:
        pos, ok = start + len(first), True
        for t in tokens[1:]:
            nxt = flat.find(_norm(t), pos)
            if nxt < 0 or nxt - pos > window:
                ok = False
                break
            pos = nxt + len(_norm(t))
        if ok:
            return True
        start = flat.find(first, start + 1)
    return False


def verify(doc_id: str, page: int, tokens: list[str], window: int | None = None) -> dict:
    """Check a citation against the indexed official text of that exact page.

    window: when set, the tokens must also appear in order and close together (e.g. a tariff code, its
    description and its rate on the same table row), not merely somewhere on the page."""
    docs, unavailable = _docs(), {u["id"] for u in manifest().get("unavailable", [])}
    if doc_id in unavailable or doc_id not in docs:
        return dict(_citation(doc_id, page), verification="source_unavailable", missing=tokens)
    ensure_index()
    text = _page_text(doc_id, page)
    if text is None:
        return dict(_citation(doc_id, page), verification="source_unavailable", missing=tokens)
    flat = _norm(text)
    missing = [t for t in tokens if _norm(t) not in flat]
    if not missing and window and not _in_sequence(flat, tokens, window):
        return dict(_citation(doc_id, page), verification="not_found_on_page", missing=[], matched=tokens,
                    detail="all terms are on the page but not together on one row")
    return dict(_citation(doc_id, page), verification="verified_on_page" if not missing else "not_found_on_page",
                missing=missing, matched=[t for t in tokens if t not in missing])


def page_text(doc_id: str, page: int) -> str | None:
    ensure_index()
    return _page_text(doc_id, page)


def absent(doc_id: str, tokens: list[str]) -> dict:
    """Check that none of the tokens occurs anywhere in a document (e.g. 'this amendment list has no Chapter 10 lines')."""
    ensure_index()
    con = _connect()
    try:
        rows = con.execute("SELECT page, text FROM pages WHERE doc_id=?", (doc_id,)).fetchall()
    finally:
        con.close()
    if not rows:
        return dict(_citation(doc_id, 1), verification="source_unavailable", found=[])
    found = [(t, r["page"]) for r in rows for t in tokens if _norm(t) in _norm(r["text"])]
    return dict(_citation(doc_id, 1), pages_checked=len(rows), found=found,
                verification="verified_absent" if not found else "present")
