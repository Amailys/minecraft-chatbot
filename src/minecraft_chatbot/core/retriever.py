"""Retrieval: dense (embeddings), BM25, hybrid (RRF fusion) and near-duplicate removal."""
import json
import math
import re
from collections import Counter
from functools import lru_cache

import chromadb

from minecraft_chatbot import config
from minecraft_chatbot.core.embeddings import embed

DUP_THRESHOLD = config.DUP_THRESHOLD   # Jaccard: above this, two chunks count as the same
RRF_K = config.RRF_K                   # standard Reciprocal Rank Fusion constant
CANDIDATES = config.CANDIDATES         # candidates kept per method before fusion


def _words(text):
    return re.findall(r"\w+", text.lower())

class BM25:
    def __init__(self, docs, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        self.tf = {i: Counter(_words(t)) for i, t in docs.items()}
        self.len = {i: sum(c.values()) for i, c in self.tf.items()}
        self.avg = sum(self.len.values()) / len(self.len)
        df = Counter(w for c in self.tf.values() for w in c)
        n = len(self.tf)
        self.idf = {w: math.log(1 + (n - d + 0.5) / (d + 0.5)) for w, d in df.items()}

    def rank(self, query, n):
        q = set(_words(query))
        scores = {}
        for i, tf in self.tf.items():
            s = 0.0
            for w in q:
                if w in tf:
                    f = tf[w]
                    s += self.idf[w] * f * (self.k1 + 1) / (
                        f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
            if s > 0:
                scores[i] = s
        return sorted(scores, key=scores.get, reverse=True)[:n]


@lru_cache(maxsize=1)
def _resources():
    """Open the ChromaDB index, load the chunks and build the BM25 index, once, on first use.
    (Loading them at import time would make the module unusable without the index.)"""
    col = chromadb.PersistentClient(path=str(config.CHROMA_DIR)).get_collection(config.COLLECTION)
    with open(config.CHUNKS_PATH, encoding="utf-8") as f:
        chunks = {c["id"]: c for c in (json.loads(l) for l in f if l.strip())}
    bm25 = BM25({i: c["text"] for i, c in chunks.items()})
    return col, chunks, bm25


def _meta(cid):
    c = _resources()[1][cid]
    return {"page": c["page"], "section": c["section"], "url": c["url"], "revid": c["revid"]}


def _dense(question, n):
    col = _resources()[0]
    qv = embed(["search_query: " + question])[0]
    res = col.query(query_embeddings=[qv], n_results=min(n, col.count()),
                    include=["distances"])
    return res["ids"][0], res["distances"][0]


def _body_tokens(doc):
    body = doc.split("\n", 1)[1] if "\n" in doc else doc
    return set(_words(body))


def _jaccard(a, b):
    return 1.0 if not a and not b else len(a & b) / len(a | b)


def _dedup(rows, k):
    kept, toks = [], []
    for cid, meta, dist, doc in rows:
        t = _body_tokens(doc)
        for j, other in enumerate(toks):
            if _jaccard(t, other) >= DUP_THRESHOLD:
                kept[j][1].setdefault("also_on", []).append(meta["page"])
                break
        else:
            kept.append((cid, dict(meta), dist, doc))
            toks.append(t)
        if len(kept) == k:
            break
    return kept


def retrieve(question, k=5, mode="dense", dedup=True):
    """mode='dense'  : embeddings only (nomic-embed-text)
       mode='hybrid' : embeddings + BM25 merged with RRF
       Returns k tuples (id, meta, distance, text)."""
    _, chunks, bm25 = _resources()
    n = max(k * 5, CANDIDATES) if dedup else k
    ids, dists = _dense(question, n if mode == "dense" else CANDIDATES)
    dist_of = dict(zip(ids, dists))

    if mode == "hybrid":
        score = Counter()
        for rank, cid in enumerate(ids, 1):
            score[cid] += 1 / (RRF_K + rank)
        for rank, cid in enumerate(bm25.rank(question, CANDIDATES), 1):
            score[cid] += 1 / (RRF_K + rank)
        ids = [cid for cid, _ in score.most_common()]

    rows = [(cid, _meta(cid), dist_of.get(cid, float("nan")), chunks[cid]["text"])
            for cid in ids]
    return _dedup(rows, k) if dedup else rows[:k]