"""Command line entry point: `minecraft-chatbot <command> [arguments]`.

Each command calls the main() function of one module, with the remaining arguments.
Modules are imported only when their command runs, so `--help` and the lightweight
commands never load ChromaDB or LangChain.
"""
import importlib
import subprocess
import sys
from pathlib import Path

COMMANDS = {
    # name: (module, description)
    "build-corpus": ("minecraft_chatbot.corpus.build", "download the wiki pages (cached)"),
    "chunk": ("minecraft_chatbot.corpus.chunker", "clean the pages and cut them into chunks"),
    "enrich": ("minecraft_chatbot.corpus.enrich_recipes", "add plain-text layouts to crafting recipes"),
    "index": ("minecraft_chatbot.core.indexing", "embed the chunks and fill the ChromaDB index"),
    "ask": ("minecraft_chatbot.core.generation", "ask a question (plain Python engine)"),
    "ask-langchain": ("minecraft_chatbot.core.rag_langchain", "ask a question (LangChain engine)"),
    "eval-retrieval": ("minecraft_chatbot.evaluation.retrieval", "hit@k and MRR of the retrieval"),
    "eval-generation": ("minecraft_chatbot.evaluation.generation", "generate answers to grade / score a graded CSV"),
    "serve": (None, "launch the backend API (FastAPI, port 8000)"),
    "app": (None, "launch the Streamlit web interface (needs the API: serve)"),
}


def usage():
    print("usage: minecraft-chatbot <command> [arguments]\n\ncommands:")
    for name, (_, desc) in COMMANDS.items():
        print(f"  {name:16s} {desc}")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        usage()
        return
    name, rest = argv[0], argv[1:]
    if name not in COMMANDS:
        usage()
        raise SystemExit(f"\nunknown command: {name}")
    if name == "serve":
        raise SystemExit(subprocess.call([sys.executable, "-m", "uvicorn", "minecraft_chatbot.api.main:app", *rest]))
    if name == "app":
        app_path = Path(__file__).parent / "ui" / "app.py"
        raise SystemExit(subprocess.call([sys.executable, "-m", "streamlit", "run", str(app_path), *rest]))
    module = importlib.import_module(COMMANDS[name][0])
    module.main(rest)
