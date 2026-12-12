"""Build the ChromaDB index: embed every chunk (nomic-embed-text) and store it with its metadata."""
import json

import chromadb

from minecraft_chatbot import config
from minecraft_chatbot.core.embeddings import embed


def build_index():
    chunks = [json.loads(l) for l in open(config.CHUNKS_PATH, encoding="utf-8")]
    print("chunks to index:", len(chunks))

    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))

    try:
        client.delete_collection(config.COLLECTION)
    except Exception:
        pass
    col = client.create_collection(config.COLLECTION, metadata={"hnsw:space": "cosine"})

    batch_size = config.EMBED_BATCH
    for i in range(0, len(chunks), batch_size):
        batch = chunks[i:i + batch_size]
        vectors = embed(["search_document: " + c["text"] for c in batch])
        col.add(
            ids=[c["id"] for c in batch],
            embeddings=vectors,
            documents=[c["text"] for c in batch],
            metadatas=[{"page": c["page"], "section": c["section"],
                        "url": c["url"], "revid": c["revid"]} for c in batch],
        )
        print(f"{min(i + batch_size, len(chunks))}/{len(chunks)}")

    print("total in the collection:", col.count())


def main(argv=None):
    build_index()


if __name__ == "__main__":
    main()
