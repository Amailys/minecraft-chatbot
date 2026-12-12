"""Minecraft RAG chatbot: retrieval (dense + dedup) then generation with Ollama.

Usage:
  minecraft-chatbot ask "How do I craft a bow?"
  minecraft-chatbot ask --all > out_gen.txt 2>&1                 # every question in eval/questions.jsonl
  minecraft-chatbot ask --all --model=mistral > out_gen_mistral.txt 2>&1
"""
import json
import re
import sys

import requests

from minecraft_chatbot import config
from minecraft_chatbot.core.retriever import retrieve

CHAT_URL = config.CHAT_URL
MODEL = config.CHAT_MODEL     # overridable with --model=mistral or --model=llama3.2:3b
K = config.TOP_K

SYSTEM = """You are a Minecraft assistant. Answer the question using ONLY the wiki excerpts provided in the context.
Rules:
- If the excerpts do not contain the answer, reply with exactly this sentence and nothing else: "I don't know based on the wiki excerpts I have."
- Use only facts explicitly written in the excerpts. Never use outside knowledge, never add details that are not in the excerpts, and never extend a rule to a similar item or block.
- Do not do calculations or unit conversions, with one exception: 1 heart = 2 HP, which you may use to convert between hearts and HP.
- Java Edition and Bedrock Edition sometimes differ: when the excerpts give different values, state both. Never attribute a rule to one edition unless the excerpt says so.
- If a fact holds only under a condition (an edition, a state of the mob, a way of killing it), always state the condition together with the fact.
- If an excerpt contains a number that answers the question, give it.
- For crafting recipes, say where each ingredient goes, using the Layout line.
- Answer only what was asked, in at most 3 short sentences. Skip secondary details.
- Cite the excerpts you used like [1], [2].
- Answer in the language of the question."""


def build_context(chunks):
    return "\n\n".join(f"[{i}] {doc}" for i, (_, _, _, doc) in enumerate(chunks, 1))


def ask(question, k=K, model=MODEL):
    chunks = retrieve(question, k=k)
    user = f"Context:\n{build_context(chunks)}\n\nQuestion: {question}"
    r = requests.post(CHAT_URL, json={
        "model": model,
        "stream": False,
        "think": False,    # qwen3: no hidden reasoning, faster
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": user}],
        # temperature 0 + fixed seed: same answers on every run (needed to compare versions)
        "options": {"temperature": 0, "seed": 0, "num_ctx": config.NUM_CTX},
    }, timeout=900)
    r.raise_for_status()
    answer = r.json()["message"]["content"]
    answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.S).strip()
    cited = {int(n) for n in re.findall(r"\[(\d+)\]", answer)}
    sources = [{"n": i, "page": m["page"], "section": m["section"], "url": m["url"],
                "distance": d, "cited": i in cited}
               for i, (_, m, d, _) in enumerate(chunks, 1)]
    return answer, sources


def show(question, model):
    answer, sources = ask(question, model=model)
    print("Q:", question)
    print("A:", answer)
    print("Sources (* = cited):")
    for s in sources:
        mark = "*" if s["cited"] else " "
        print(f" {mark}[{s['n']}] {s['page']} > {s['section']}  (d={s['distance']:.3f})  {s['url']}")
    print()


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    model = MODEL
    for a in list(args):
        if a.startswith("--model="):
            model = a.split("=", 1)[1]
            args.remove(a)
    print("model:", model)
    if args and args[0] == "--all":
        with open(config.QUESTIONS_DEV, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    q = json.loads(line)
                    print(f"--- {q['id']} [{q['type']}]")
                    show(q["question"], model)
    elif args:
        show(" ".join(args), model)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()