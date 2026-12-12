"""Generation benchmark: the chatbot answers, YOU grade the answers by hand.

1) minecraft-chatbot eval-generation [--model=mistral] [--engine=langchain] [--questions=eval/questions_test.jsonl]
      Asks every question of the question file (default: eval/questions.jsonl) and writes eval/results_<model>.csv
      (id, type, question, answer, sources, grade, comment).
      --engine=langchain uses the LangChain engine instead of the plain Python one
      (file results_<model>_langchain.csv).
      --questions=FILE uses another question file (e.g. the held-out test set); the CSV then
      gets the suffix _test: results_<model>_test.csv.
      If the CSV already exists, the grades you typed are KEPT when the answer is unchanged
      (answers are deterministic: temperature 0, fixed seed); otherwise the grade is cleared.
2) Open the CSV (Numbers / Excel) and fill the grade column (and comment if useful) with one letter:
      C = correct       : every fact of your wiki answer is there, nothing false
      I = incomplete    : nothing false, but an important fact is missing
      M = misleading    : contains a false statement, or a true one stripped of its condition
      A = wrong abstain : "I don't know" although the answer is in the corpus
      R = correct refusal : no answer in the corpus, and the chatbot says "I don't know"
      X = hallucination : no answer in the corpus, but the chatbot answers anyway
3) minecraft-chatbot eval-generation --score eval/results_qwen3_8b.csv
      Prints the results table (to paste into the README).
"""
import csv
import json
import math
import os
import sys
from pathlib import Path

from minecraft_chatbot import config

QUESTIONS = str(config.QUESTIONS_DEV)
FIELDS = ["id", "type", "question", "answer", "sources", "grade", "comment"]
ANSWERABLE = ("C", "I", "M", "A")
UNANSWERABLE = ("R", "X")


def csv_path(model, engine="direct", questions=QUESTIONS):
    suffix = "" if engine == "direct" else "_" + engine
    if Path(questions).resolve() != config.QUESTIONS_DEV.resolve():
        suffix += "_test"
    name = "results_" + model.replace(":", "_").replace("/", "_") + suffix + ".csv"
    return str(config.EVAL_DIR / name)


def read_csv(path):
    """Read the CSV even if it was re-saved by Numbers / Excel (';' or tab separator,
    spaces or capitals in column names, different encoding)."""
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-16", "mac-roman"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeError:
            continue
    first = text.splitlines()[0] if text else ""
    delim = max(",;\t", key=first.count)
    rows = list(csv.DictReader(text.splitlines(), delimiter=delim))
    rows = [{(k or "").strip().lower(): (v or "") for k, v in r.items()} for r in rows]
    if rows and "grade" not in rows[0]:
        raise SystemExit(f"{path}: column 'grade' not found. Columns read: {list(rows[0])}")
    return rows


def run(model, engine="direct", questions_file=QUESTIONS):
    # late import: --score mode does not need Ollama
    if engine == "langchain":
        from minecraft_chatbot.core.rag_langchain import ask
    else:
        from minecraft_chatbot.core.generation import ask

    with open(questions_file, encoding="utf-8") as f:
        questions = [json.loads(l) for l in f if l.strip()]
    path = csv_path(model, engine, questions_file)
    old = {r["id"]: r for r in read_csv(path)} if os.path.exists(path) else {}
    kept = changed = 0
    rows = []
    for q in questions:
        answer, sources = ask(q["question"], model=model)
        prev = old.get(q["id"])
        grade = comment = ""
        if prev and prev.get("grade"):
            if prev["answer"] == answer:
                grade, comment = prev["grade"], prev.get("comment", "")
                kept += 1
            else:
                changed += 1
        rows.append({"id": q["id"], "type": q["type"], "question": q["question"], "answer": answer,
                     "sources": " ; ".join(f"{s['page']} > {s['section']}" for s in sources),
                     "grade": grade, "comment": comment})
        print(q["id"], "ok", flush=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"\nwritten: {os.path.relpath(path)}")
    print(f"grades kept: {kept} | answers changed (to regrade): {changed}")


def wilson(k, n, z=1.96):
    """95% Wilson confidence interval for a proportion k/n."""
    if n == 0:
        return 0.0, 0.0
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


def score(path):
    rows = read_csv(path)
    todo = [r["id"] for r in rows if not r["grade"].strip()]
    bad = [r["id"] for r in rows
           if r["grade"].strip() and r["grade"].strip().upper() not in ANSWERABLE + UNANSWERABLE]
    if bad:
        print("unknown letters:", ", ".join(bad))
    if todo:
        print("not graded yet:", ", ".join(todo))
        print()
    g = {r["id"]: r["grade"].strip().upper() for r in rows if r["grade"].strip()}
    ans = [r for r in rows if r["type"] != "unanswerable" and r["id"] in g]
    una = [r for r in rows if r["type"] == "unanswerable" and r["id"] in g]
    n = len(ans)
    cnt = {k: sum(g[r["id"]] == k for r in ans) for k in ANSWERABLE}
    lo, hi = wilson(cnt["C"], n)
    print(f"Questions answerable from the corpus (n={n})")
    print("| Grade | Count | Share |")
    print("|---|---|---|")
    for k, name in (("C", "Correct"), ("I", "Incomplete"), ("M", "Misleading"), ("A", "Wrong abstention")):
        print(f"| {k} - {name} | {cnt[k]} | {cnt[k] / n:.0%} |" if n else f"| {k} | 0 | - |")
    if n:
        print(f"\nCorrect answers: {cnt['C']}/{n} = {cnt['C'] / n:.0%} (95% confidence interval: {lo:.0%} to {hi:.0%})")
        print(f"Answers without a false statement (C + I + A): {(cnt['C'] + cnt['I'] + cnt['A']) / n:.0%}")
    m = len(una)
    if m:
        r_ok = sum(g[r["id"]] == "R" for r in una)
        print(f"\nQuestions with no answer in the corpus (n={m}): correct refusals {r_ok}/{m}, hallucinations {m - r_ok}/{m}")
    by_type = {}
    for r in ans:
        by_type.setdefault(r["type"], []).append(g[r["id"]])
    print("\nBy type (correct / total):")
    for t in sorted(by_type):
        print(f"   {t:12s} {by_type[t].count('C')}/{len(by_type[t])}")


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] == "--score":
        score(args[1])
    else:
        model, engine, qfile = "qwen3:8b", "direct", QUESTIONS
        for a in args:
            if a.startswith("--model="):
                model = a.split("=", 1)[1]
            elif a.startswith("--engine="):
                engine = a.split("=", 1)[1]
            elif a.startswith("--questions="):
                qfile = a.split("=", 1)[1]
        run(model, engine, qfile)


if __name__ == "__main__":
    main()