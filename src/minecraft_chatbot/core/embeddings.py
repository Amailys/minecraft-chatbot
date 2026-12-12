"""Embedding calls to Ollama (nomic-embed-text). Used by the indexer and the retriever."""
import requests

from minecraft_chatbot import config


def embed(texts):
    r = requests.post(config.EMBED_URL, json={"model": config.EMBED_MODEL, "input": texts,
                                              "options": {"num_ctx": config.NUM_CTX}}, timeout=600)
    r.raise_for_status()
    return r.json()["embeddings"]
