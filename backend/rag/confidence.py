"""
Confidence scoring — composite score across three signals:
  50% semantic similarity (retrieval quality)
  30% LLM self-score    (model confidence in its own answer)
  20% citation coverage (how many retrieved chunks were cited)
"""

from .retriever import RetrievedChunk
from core.config import ESCALATION_THRESHOLD


def compute_confidence(
    retrieved: list[RetrievedChunk],
    llm_self_score: float,
    answer: str,
    top_k: int = 5,
    w_sim: float = 0.5,
    w_llm: float = 0.3,
    w_cite: float = 0.2,
) -> float:
    """Return a weighted confidence score in [0, 1]."""
    similarity_score = retrieved[0].similarity_score if retrieved else 0.0
    citation_coverage = _citation_coverage(answer, retrieved, top_k)
    score = (w_sim * similarity_score) + (w_llm * llm_self_score) + (w_cite * citation_coverage)
    return round(min(max(score, 0.0), 1.0), 4)


def should_escalate(confidence: float) -> bool:
    return confidence < ESCALATION_THRESHOLD


def build_ticket(query: str, confidence: float) -> dict:
    priority = "High" if confidence < 0.50 else "Medium"
    tags = [w.lower() for w in query.split() if len(w) > 4][:5]
    return {
        "id": f"TIC-{abs(hash(query)) % 9000 + 1000}",
        "priority": priority,
        "assigned_team": "IT Systems Team",
        "eta": "4h",
        "tags": tags,
    }


def _citation_coverage(answer: str, retrieved: list[RetrievedChunk], top_k: int) -> float:
    cited = sum(1 for i in range(1, len(retrieved) + 1) if f"[{i}]" in answer)
    return min(cited / max(top_k, 1), 1.0)
