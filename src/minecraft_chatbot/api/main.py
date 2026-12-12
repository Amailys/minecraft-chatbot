"""HTTP backend: exposes the RAG pipeline (retrieval + generation) through a small FastAPI app.

Run:  minecraft-chatbot serve          (then open http://localhost:8000/docs)
Needs Ollama running and the index built (minecraft-chatbot index).
"""
from functools import lru_cache
from typing import Literal

import requests
from chromadb.errors import NotFoundError
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from minecraft_chatbot import config

app = FastAPI(
    title="Minecraft wiki chatbot API",
    description="RAG over a subset of the English Minecraft Wiki, answered by a local LLM (Ollama).",
)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000, examples=["How do I craft a bow?"])
    engine: Literal["python", "langchain"] = "python"


class Source(BaseModel):
    n: int
    page: str
    section: str
    url: str
    distance: float
    cited: bool


class AskResponse(BaseModel):
    answer: str
    sources: list[Source]
    model: str
    engine: str


@lru_cache(maxsize=None)
def _engine(name):
    """Return the ask() function of one engine; imported on first use (it opens the index)."""
    if name == "langchain":
        from minecraft_chatbot.core.rag_langchain import ask
    else:
        from minecraft_chatbot.core.generation import ask
    return ask


@app.get("/health")
def health():
    return {"status": "ok", "model": config.CHAT_MODEL}


# A plain `def` (not `async def`): FastAPI runs it in a thread pool, so a slow LLM call
# does not block the server.
@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest):
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="The question is empty.")
    try:
        answer, sources = _engine(req.engine)(question, model=config.CHAT_MODEL)
    except (requests.exceptions.RequestException, ConnectionError) as e:   # plain engine / LangChain engine
        raise HTTPException(status_code=503, detail=f"Ollama is not reachable at {config.OLLAMA_URL} ({type(e).__name__}).")
    except (FileNotFoundError, NotFoundError):   # no chunks file / no Chroma collection
        raise HTTPException(status_code=503, detail="The index is missing. Build it first: minecraft-chatbot index.")
    return AskResponse(answer=answer, sources=sources, model=config.CHAT_MODEL, engine=req.engine)
