"""Evaluate retrieval quality on a question file.

Metrics: hit@1/3/5/10 and MRR, overall and per question type.
'unanswerable' questions are left out (they test the chatbot's "I don't know"
in eval_generation.py).

Usage:
  minecraft-chatbot eval-retrieval [dense|hybrid] [--questions=FILE] > out_file.txt 2>&1
  (default questions file: eval/questions.jsonl, the dev set)
"""
import json
import os
import sys
from collections import defaultdict

from minecraft_chatbot import config
from minecraft_chatbot.core.retriever import retrieve

QUESTIONS = str(config.QUESTIONS_DEV)
CHUNKS = config.CHUNKS_PATH
KS = (1, 3, 5, 10)
TOP = max(KS)


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def relevant(q, meta, doc):
    """A chunk is relevant if it has the right page, the right section (when given)
    and contains at least one of the must_contain strings (when given)."""
    if meta["page"] not in q["expected_pages"]:
        return False
    secs = q.get("expected_sections")
    if secs and meta["section"] not in secs:
        return False
    must = q.get("must_contain")
    if must and not any(m.lower() in doc.lower() for m in must):
        return False
    return True


def validate(questions, chunks):
    """Check that every question can be satisfied by at least one chunk (same rule as relevant())."""
    pages = defaultdict(list)
    for c in chunks:
        pages[c["page"]].append(c)
    ok = True
    for q in questions:
        if q["type"] == "unanswerable":
            continue
        for p in q["expected_pages"]:
            if p not in pages:
                print(f"[!] {q['id']}: unknown page '{p}'")
                ok = False
                continue
            secs = {c["section"] for c in pages[p]}
            want = q.get("expected_sections") or []
            for s in want:
                if s not in secs:
                    print(f"[!] {q['id']}: section '{s}' missing from {p} (sections: {sorted(secs)})")
                    ok = False
        # same rule as relevant(): expected_pages are alternatives, so at least ONE chunk
        # of the listed pages must satisfy the question (not one chunk on every page)
        if not any(relevant(q, c, c["text"]) for c in chunks):
            print(f"[!] {q['id']}: no chunk satisfies pages/sections/must_contain")
            ok = False
    print("validation:", "OK" if ok else "PROBLEMS (see [!] above)")
    print()


def summarize(rows, title):
    if not rows:
        return
    print(f"{title} (n={len(rows)})")
    parts = [f"hit@{k}={sum(1 for r in rows if r['rank'] and r['rank'] <= k) / len(rows):.2f}" for k in KS]
    mrr = sum(1 / r["rank"] for r in rows if r["rank"]) / len(rows)
    print("  " + "  ".join(parts) + f"  MRR={mrr:.3f}")


def evaluate(mode, questions_file):
    questions = load_jsonl(questions_file)
    chunks = load_jsonl(CHUNKS)
    print("questions file:", os.path.relpath(questions_file))
    print("retrieval mode:", mode)
    validate(questions, chunks)

    rows = []
    for q in questions:
        if q["type"] == "unanswerable":
            continue
        res = retrieve(q["question"], k=TOP, mode=mode)
        rank = None
        for i, (cid, meta, dist, doc) in enumerate(res, 1):
            if relevant(q, meta, doc):
                rank = i
                break
        rows.append({"q": q, "rank": rank, "res": res})

    print("=" * 20, "Overall results")
    summarize(rows, "all")

    print()
    print("=" * 20, "By type")
    for t in sorted({r["q"]["type"] for r in rows}):
        summarize([r for r in rows if r["q"]["type"] == t], f"type {t}")

    print()
    print("=" * 20, "Per-question detail")
    for r in rows:
        q = r["q"]
        print(f"{q['id']} [{q['type']}] rank={r['rank']}  {q['question']}")
        if r["rank"] is None or r["rank"] > 1:
            for i, (cid, meta, dist, doc) in enumerate(r["res"][:3], 1):
                print(f"     {i}. {cid:28s} {meta['section']:15s} d={dist:.3f}")

    multi = [r for r in rows if r["q"]["type"] == "multi-page"]
    if multi:
        print()
        print("Note (multi-page questions): a single expected chunk is enough for the hit above;")
        print("a complete answer needs both pages in the top-k.")
        for r in multi:
            got = {m["page"] for _, m, _, d in r["res"][:5] if relevant(r["q"], m, d)}
            print(f"  {r['q']['id']} relevant pages in the top 5: {sorted(got)} / {r['q']['expected_pages']}")


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    mode, qfile = "dense", QUESTIONS
    for a in args:
        if a.startswith("--questions="):
            qfile = a.split("=", 1)[1]
        else:
            mode = a
    if mode not in ("dense", "hybrid"):
        raise SystemExit("mode must be 'dense' or 'hybrid'")
    evaluate(mode, qfile)


if __name__ == "__main__":
    main()