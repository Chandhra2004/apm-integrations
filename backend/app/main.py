
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.database import init_db, get_db
from app.providers import seed_providers, search_providers, get_provider
from app.llm import ask_nemotron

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