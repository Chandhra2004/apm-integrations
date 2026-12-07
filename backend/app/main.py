
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from app.database import init_db, get_db
from app.providers import seed_providers, search_providers, get_provider
from app.llm import ask_nemotron
from app.rag.ingestion import ingest_provider
from app.rag.retriever import retrieve_documents
from app.services.rag_service import answer_with_rag
from app.services.research_service import (run_research, DEFAULT_QUESTION)
from app.rag.discovery import discover_sources


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()

    db = next(get_db())
    try:
        seed_providers(db)
    finally:
        db.close()

    yield

app = FastAPI(
    title="APM Integrations API",
    description="OAuth integration research for AI agent builders",
    version="0.1.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def root():
    return {
        "message": "APM Integrations API is running",
        "docs": "/docs"
    }

@app.get("/api/health")
def health():
    return {
        "status": "healthy",
        "service": "APM Integrations API"
    }

@app.get("/api/providers")
def list_providers(
    search: str = "",
    db: Session = Depends(get_db)
):
    providers = search_providers(db, search)

    return [
        {
            "id": p.id,
            "name": p.name,
            "category": p.category,
            "description": p.description,
            "documentation_url": p.documentation_url
        }
        for p in providers
    ]

@app.get("/api/providers/{name}")
def provider_details(
    name: str,
    db: Session = Depends(get_db)
):
    provider = get_provider(db, name)

    if not provider:
        raise HTTPException(
            status_code=404,
            detail="Provider not found"
        )

    return {
        "id": provider.id,
        "name": provider.name,
        "category": provider.category,
        "description": provider.description,
        "documentation_url": provider.documentation_url
    }

@app.get("/api/llm-status")
def llm_status():
    from app.config import NVIDIA_API_KEY, NVIDIA_MODEL

    return {
        "configured": bool(NVIDIA_API_KEY),
        "model": NVIDIA_MODEL
    }

@app.post("/api/test-llm")
def test_llm():
    try:
        answer = ask_nemotron(
            "Explain OAuth 2.0 in three simple sentences."
        )
        return {
            "status": "success",
            "model_response": answer
        }
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"LLM request failed: {str(exc)}"
        )


class IngestionRequest(BaseModel):
    provider: str = Field(min_length=1, max_length=100)


class ResearchRequest(BaseModel):
    provider: str = Field(min_length=1, max_length=100)
    question: str = Field(min_length=1, max_length=2000)


@app.post("/api/rag/ingest")
def ingest(request: IngestionRequest):
    return ingest_provider(request.provider)


@app.post("/api/rag/retrieve")
def retrieve(request: ResearchRequest):
    return {
        "provider": request.provider,
        "question": request.question,
        "documents": retrieve_documents(
            request.provider,
            request.question
        )
    }


@app.post("/api/rag/ask")
def ask(request: ResearchRequest):
    try:
        return answer_with_rag(
            request.provider,
            request.question
        )

    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Research generation failed."
        )


class AgentResearchRequest(BaseModel):

    provider: str = Field(
        min_length=1,
        max_length=100
    )

    question: str = Field(
        default=DEFAULT_QUESTION,
        min_length=1,
        max_length=2000
    )

    force_refresh: bool = False


@app.post("/api/research")
def research(request: AgentResearchRequest):

    try:
        return run_research(
            provider=request.provider,
            question=request.question,
            force_refresh=request.force_refresh
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc)
        )

    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Research workflow failed."
        )


@app.get("/api/research/discover/{provider}")
def discover(provider: str):

    if not provider.strip() or len(provider) > 100:
        raise HTTPException(
            status_code=400,
            detail="Invalid provider name"
        )

    return discover_sources(provider)
