"""
RAG Pipeline — orchestrates retrieval → LLM → confidence scoring.
Holds a single Retriever instance that is initialized once at server startup.
"""

import logging
import os
from dataclasses import dataclass
from typing import Optional

from .confidence import build_ticket, compute_confidence, should_escalate
from .llm import call_llm
from .retriever import RetrievedChunk, Retriever

logger = logging.getLogger(__name__)

TOP_K = 5
_retriever: Optional[Retriever] = None


@dataclass
class RAGResponse:
    """Structured response returned to the API layer."""
    answer: str
    citations: list[dict]
    confidence_score: float
    escalated: bool
    ticket: Optional[dict]


def initialize(bucket: Optional[str] = None) -> bool:
    """Load chunks from S3 and build the FAISS index. Called once at startup."""
    global _retriever
    bucket = bucket or os.getenv("S3_BUCKET_NAME")
    if not bucket:
        logger.error("S3_BUCKET_NAME is not set — RAG pipeline cannot initialize.")
        return False

    _retriever = Retriever()
    count = _retriever.load_from_s3(bucket)
    if count == 0:
        logger.error("No chunks loaded from S3. Check bucket and ingestion/ prefix.")
        return False

    logger.info("RAG pipeline ready — %d chunks indexed.", count)
    return True


def ask(query: str) -> RAGResponse:
    """Run the full RAG pipeline for a user query."""
    if _retriever is None:
        raise RuntimeError("RAG pipeline not initialized. Call pipeline.initialize() first.")

    # 1. Retrieve
    retrieved: list[RetrievedChunk] = _retriever.search(query, top_k=TOP_K)

    # 2. Generate
    answer, llm_self_score = call_llm(query, retrieved)

    # 3. Score
    confidence = compute_confidence(retrieved, llm_self_score, answer, top_k=TOP_K)
    escalated = should_escalate(confidence)
    ticket = build_ticket(query, confidence) if escalated else None

    # 4. Build citations
    citations = [
        {"source": r.chunk.source, "snippet": r.chunk.content[:150]}
        for r in retrieved
    ]

    logger.info(
        "query=%r confidence=%.4f escalated=%s",
        query[:60], confidence, escalated,
    )

    return RAGResponse(
        answer=answer,
        citations=citations,
        confidence_score=confidence,
        escalated=escalated,
        ticket=ticket,
    )
