"""Same RAG chatbot as search.py, built with LangChain.

What LangChain does here:
  - OllamaEmbeddings: embeds the question (nomic-embed-text)
  - Chroma (langchain_chroma): queries the index data/chroma built by `minecraft-chatbot index`
  - a custom retriever (BaseRetriever): searches, then drops near-duplicate chunks
  - ChatPromptTemplate: the prompt (system + context + question)
  - ChatOllama: the LLM (qwen3:8b), temperature 0 + seed 0 for reproducible answers
  - an LCEL chain: question -> retriever -> prompt -> LLM -> text

Usage:
  minecraft-chatbot ask-langchain "How do I craft a bow?"
  minecraft-chatbot ask-langchain --model=mistral "How do I craft a bow?"
"""
import re
import sys

from langchain_chroma import Chroma
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.retrievers import BaseRetriever
from langchain_core.runnables import RunnableLambda, RunnableParallel, RunnablePassthrough
from langchain_ollama import ChatOllama, OllamaEmbeddings

from minecraft_chatbot import config
from minecraft_chatbot.core.generation import SYSTEM   # same prompt as the plain engine: a single version to maintain

MODEL = config.CHAT_MODEL
EMBED_MODEL = config.EMBED_MODEL
DB_DIR = str(config.CHROMA_DIR)
COLLECTION = config.COLLECTION
K = config.TOP_K
DUP_THRESHOLD = config.DUP_THRESHOLD   # Jaccard: above this, two chunks count as the same


class NomicEmbeddings(OllamaEmbeddings):
    def embed_query(self, text):
        return super().embed_documents(["search_query: " + text])[0]

    def embed_documents(self, texts):
        return super().embed_documents(["search_document: " + t for t in texts])

def _tokens(doc):
    body = doc.page_content.split("\n", 1)[1] if "\n" in doc.page_content else doc.page_content
    return set(re.findall(r"\w+", body.lower()))


def _jaccard(a, b):
    return 1.0 if not a and not b else len(a & b) / len(a | b)


class DedupRetriever(BaseRetriever):
    """Find the closest chunks (cosine distance), then drop near-duplicates
    (e.g. the same recipe on several pages). Keeps the distance in the metadata."""
    store: Chroma
    k: int = K
    fetch_k: int = config.CANDIDATES

    def _get_relevant_documents(self, query: str, *, run_manager: CallbackManagerForRetrieverRun):
        hits = self.store.similarity_search_with_score(query, k=self.fetch_k)
        kept, toks = [], []
        for doc, dist in hits:
            doc.metadata["distance"] = dist
            t = _tokens(doc)
            for j, other in enumerate(toks):
                if _jaccard(t, other) >= DUP_THRESHOLD:
                    kept[j].metadata.setdefault("also_on", []).append(doc.metadata["page"])
                    break
            else:
                kept.append(doc)
                toks.append(t)
            if len(kept) == self.k:
                break
        return kept


PROMPT = ChatPromptTemplate.from_messages([
    ("system", "{system}"),
    ("human", "Context:\n{context}\n\nQuestion: {question}"),
])


def format_docs(docs):
    return "\n\n".join(f"[{i}] {d.page_content}" for i, d in enumerate(docs, 1))


def build_chain(model=MODEL, k=K, embeddings=None, llm=None):
    """embeddings / llm can be injected (handy to test without Ollama)."""
    embeddings = embeddings or NomicEmbeddings(model=EMBED_MODEL, base_url=config.OLLAMA_URL, num_ctx=config.NUM_CTX)
    llm = llm or ChatOllama(model=model, base_url=config.OLLAMA_URL, temperature=0, seed=0,
                            num_ctx=config.NUM_CTX, reasoning=False)
    store = Chroma(collection_name=COLLECTION, persist_directory=DB_DIR, embedding_function=embeddings)
    retriever = DedupRetriever(store=store, k=k)

    generate = (
        RunnableLambda(lambda x: {"system": SYSTEM, "context": format_docs(x["docs"]),
                                  "question": x["question"]})
        | PROMPT | llm | StrOutputParser()
    )
    # output: {"question": ..., "docs": [...], "answer": ...}
    return (RunnableParallel(question=RunnablePassthrough(), docs=retriever)
            | RunnablePassthrough.assign(answer=generate))


_CHAINS = {}


def ask(question, k=K, model=MODEL):
    """Same signature and return value as search.ask: (answer, sources)."""
    if (model, k) not in _CHAINS:
        _CHAINS[(model, k)] = build_chain(model, k)
    out = _CHAINS[(model, k)].invoke(question)
    answer = re.sub(r"<think>.*?</think>", "", out["answer"], flags=re.S).strip()
    cited = {int(n) for n in re.findall(r"\[(\d+)\]", answer)}
    sources = [{"n": i, "page": d.metadata["page"], "section": d.metadata["section"],
                "url": d.metadata["url"], "distance": d.metadata["distance"], "cited": i in cited}
               for i, d in enumerate(out["docs"], 1)]
    return answer, sources


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    model = MODEL
    for a in list(args):
        if a.startswith("--model="):
            model = a.split("=", 1)[1]
            args.remove(a)
    if not args:
        print(__doc__)
        return
    q = " ".join(args)
    answer, sources = ask(q, model=model)
    print("Q:", q)
    print("A:", answer)
    print("Sources (* = cited):")
    for s in sources:
        print(f" {'*' if s['cited'] else ' '}[{s['n']}] {s['page']} > {s['section']}  (d={s['distance']:.3f})  {s['url']}")


if __name__ == "__main__":
    main()