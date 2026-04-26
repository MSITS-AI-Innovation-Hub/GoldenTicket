"""
Chat router — exposes the /ask endpoint that runs the RAG pipeline.
Attached to the FastAPI app in main.py under /api/v1/chat.
"""

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from rag import pipeline

logger = logging.getLogger(__name__)

router = APIRouter()


class AskRequest(BaseModel):
    query: str


class AskResponse(BaseModel):
    answer: str
    citations: list[dict]
    confidence: float
    escalated: bool
    ticket: dict | None


@router.post("/ask", response_model=AskResponse)
def ask(req: AskRequest):
    """Accept a natural language IT question and return a RAG-grounded answer."""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")

    try:
        result = pipeline.ask(req.query)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        logger.exception("Unexpected error during RAG pipeline execution.")
        raise HTTPException(status_code=500, detail="Internal server error.")

    return AskResponse(
        answer=result.answer,
        citations=result.citations,
        confidence=result.confidence_score,
        escalated=result.escalated,
        ticket=result.ticket,
    )
