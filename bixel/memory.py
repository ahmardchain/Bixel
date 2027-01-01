"""Long memory: every lesson and every mistake, searchable by meaning.

With a Pinecone connector, each child gets their own namespace in one
integrated-embedding index (Pinecone does the embedding). Without one, a
small keyword search over SQLite stands in, so nothing breaks offline.

Set BIXEL_PINECONE_INDEX_URL to the connector base for the index host.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time

import httpx

from . import config, store
from .gateway import PINECONE_INDEX

log = logging.getLogger("bixel.memory")
API_VERSION = "2025-10"


def namespace() -> str:
    if config.COPY.get():
        return "demo-" + hashlib.sha256(config.COPY.get().encode()).hexdigest()[:16]
    return config.env("BIXEL_KID_ID") or re.sub(r"\W+", "-", store_kid_name().lower())


def store_kid_name() -> str:
    return config.Kid.load().name


def _local_init(c) -> None:
    c.execute("CREATE TABLE IF NOT EXISTS memories (id TEXT PRIMARY KEY, at REAL, kind TEXT,"
              " topic TEXT, text TEXT)")


def remember(mid: str, text: str, kind: str, topic: str = "") -> None:
    with store.db() as c:
        _local_init(c)
        c.execute("INSERT OR REPLACE INTO memories VALUES (?,?,?,?,?)", (mid, time.time(), kind, topic, text))
    if PINECONE_INDEX.mode == "mock":
        return
    try:
        rec = {"_id": mid, "text": text, "kind": kind, "topic": topic or "general"}
        PINECONE_INDEX.request(
            "POST", f"/records/namespaces/{namespace()}/upsert", content=json.dumps(rec) + "\n",
            headers={"Content-Type": "application/x-ndjson", "X-Pinecone-API-Version": API_VERSION})
    except Exception as e:  # noqa: BLE001
        log.warning("pinecone upsert failed, kept locally: %s", e)


def recall(query: str, k: int = 5) -> list[dict]:
    if PINECONE_INDEX.mode != "mock":
        try:
            r = PINECONE_INDEX.request(
                "POST", f"/records/namespaces/{namespace()}/search",
                json={"query": {"inputs": {"text": query}, "top_k": k},
                      "fields": ["text", "kind", "topic"]},
                headers={"X-Pinecone-API-Version": API_VERSION})
            hits = r.json().get("result", {}).get("hits", [])
            return [{"id": h["_id"], "score": h["_score"], **h.get("fields", {})} for h in hits]
        except Exception as e:  # noqa: BLE001
            log.warning("pinecone search failed, using local: %s", e)
    words = set(re.findall(r"[a-z0-9]+", query.lower()))
    with store.db() as c:
        _local_init(c)
        rows = c.execute("SELECT * FROM memories").fetchall()
    scored = []
    for r in rows:
        w = set(re.findall(r"[a-z0-9]+", r["text"].lower()))
        s = len(words & w) / (len(words) or 1)
        if s > 0:
            scored.append({"id": r["id"], "score": round(s, 3), "text": r["text"],
                           "kind": r["kind"], "topic": r["topic"]})
    scored.sort(key=lambda x: -x["score"])
    return scored[:k]


def forget_all() -> bool:
    """Delete every memory of this child. False if Pinecone could not be cleared."""
    with store.db() as c:
        _local_init(c)
        c.execute("DELETE FROM memories")
    if PINECONE_INDEX.mode == "mock":
        return True
    try:
        # The Sprites connector refuses DELETE /namespaces but allows this.
        PINECONE_INDEX.request("POST", "/vectors/delete",
                               json={"deleteAll": True, "namespace": namespace()},
                               headers={"X-Pinecone-API-Version": API_VERSION})
    except httpx.HTTPStatusError as e:
        if e.response.status_code != 404:  # 404: nothing was ever stored
            log.warning("pinecone delete failed: %s", e)
            return False
    except Exception as e:  # noqa: BLE001
        log.warning("pinecone delete failed: %s", e)
        return False
    return True
