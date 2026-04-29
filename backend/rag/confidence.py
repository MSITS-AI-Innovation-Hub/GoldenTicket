"""
Confidence Scoring — determines how trustworthy the AI's answer is
and whether it should be escalated to a human IT agent.

HOW THE SCORE WORKS:
    The final confidence is a weighted combination of three signals:

    ┌─────────────────────────────────────────────────────────────┐
    │ Final Score = (50% × retrieval quality)                     │
    │             + (30% × LLM self-score)                        │
    │             + (20% × citation coverage)                     │
    └─────────────────────────────────────────────────────────────┘

    Signal 1 — Retrieval Quality (50% weight):
        How similar was the best document chunk to the question?
        Comes from OpenSearch's k-NN similarity score.
        High = OpenSearch found very relevant documents.
        Low  = The question doesn't match any documents well.

    Signal 2 — LLM Self-Score (30% weight):
        Did the LLM produce a confident answer or admit it doesn't know?
        0.85 = LLM gave a substantive answer
        0.40 = LLM said "I don't have enough information"
        0.10 = LLM call failed

    Signal 3 — Citation Coverage (20% weight):
        How many of the retrieved chunks did the LLM actually cite?
        If we gave it 5 chunks and it cited 4 of them, coverage = 0.80.
        High coverage = the LLM found multiple sources useful = more trustworthy.
        Low coverage  = the LLM only used 1 source = less cross-referenced.

ESCALATION:
    If the final score is below 0.70, we create a support ticket.
    This means a human IT agent should review and respond to the user.

TICKET PRIORITY:
    < 0.50  → High priority   (the AI was really struggling)
    < 0.70  → Medium priority  (the AI was somewhat uncertain)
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
    """
    Calculate a weighted confidence score between 0.0 and 1.0.

    Args:
        retrieved:       The chunks returned by OpenSearch (with their similarity scores)
        llm_self_score:  The LLM's self-reported confidence (from llm.py)
        answer:          The LLM's generated answer text (to check for citations)
        top_k:           How many chunks we asked for (used to normalize citation coverage)
        w_sim:           Weight for retrieval similarity (default 50%)
        w_llm:           Weight for LLM self-score (default 30%)
        w_cite:          Weight for citation coverage (default 20%)

    Returns:
        A float between 0.0 and 1.0 representing overall confidence
    """
    # Signal 1: Best retrieval similarity score
    # We use the FIRST (top) result's score because it's the most relevant
    similarity_score = retrieved[0].similarity_score if retrieved else 0.0

    # Signal 2: LLM self-score (passed in directly)
    # Already a float between 0.0 and 1.0

    # Signal 3: Citation coverage
    citation_coverage = _citation_coverage(answer, retrieved, top_k)

    # Weighted combination
    score = (w_sim * similarity_score) + (w_llm * llm_self_score) + (w_cite * citation_coverage)

    # Clamp to [0.0, 1.0] — just in case the math goes slightly out of bounds
    return round(min(max(score, 0.0), 1.0), 4)


def should_escalate(confidence: float) -> bool:
    """
    Returns True if the confidence score is too low and a human should handle this.

    The threshold is 0.70, meaning:
      - 0.70 or above → AI is confident enough, no escalation needed
      - Below 0.70    → AI is uncertain, create a support ticket
    """
    return confidence < ESCALATION_THRESHOLD


def build_ticket(query: str, confidence: float) -> dict:
    """
    Build a mock support ticket payload for escalated queries.

    In production, this would call a real ticketing API (ServiceNow, osTicket, etc.)
    For the PoC, we just create a dictionary with ticket metadata.

    Args:
        query:      The user's original question
        confidence: The AI's confidence score (determines ticket priority)

    Returns:
        A dictionary representing the ticket
    """
    # High priority if confidence was really low, Medium otherwise
    priority = "High" if confidence < 0.50 else "Medium"

    # Extract meaningful words from the query as tags
    # We skip short words (likely articles/prepositions like "the", "to", "a")
    tags = [word.lower() for word in query.split() if len(word) > 4][:5]

    return {
        "id": f"TIC-{abs(hash(query)) % 9000 + 1000}",
        "priority": priority,
        "assigned_team": "IT Systems Team",
        "eta": "4h",
        "tags": tags,
    }


def _citation_coverage(answer: str, retrieved: list[RetrievedChunk], top_k: int) -> float:
    """
    Check how many of the retrieved chunks the LLM actually cited in its answer.

    The LLM is instructed to use citations like [1], [2], [3] etc.
    This function counts how many of those markers appear in the answer text.

    Example:
        If we retrieved 5 chunks and the answer contains [1], [3], [4]:
        → 3 out of 5 cited → coverage = 0.60

    Why this matters:
        If the LLM cited multiple sources, it cross-referenced information,
        which generally means a more reliable answer.
    """
    cited = sum(1 for i in range(1, len(retrieved) + 1) if f"[{i}]" in answer)
    return min(cited / max(top_k, 1), 1.0)
