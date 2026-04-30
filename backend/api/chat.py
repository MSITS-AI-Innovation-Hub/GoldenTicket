"""
Chat API Router — the main endpoint users interact with.

HOW THIS FILE FITS IN THE SYSTEM:
    main.py  --(mounts this router at /api/v1/chat)--> chat.py
    
    When a user sends a POST to /api/v1/chat/query:
      1. FastAPI validates the JSON body against ChatRequest (from schemas.py)
      2. We call mock_rag_pipeline() to simulate an AI response
      3. If the confidence is below the threshold, we call create_ticket() (from ticketing.py)
      4. We return a ChatResponse with the answer, score, sources, and escalation info

WHAT'S MOCK vs. REAL:
    Right now, mock_rag_pipeline() returns hardcoded responses. Later, Nishat's team
    will replace it with the actual RAG retrieval + LLM generation logic. The rest of
    this file (the endpoint, escalation logic, schemas) stays exactly the same.
"""

import logging
from fastapi import APIRouter

from api.schemas import ChatRequest, ChatResponse
from services.ticketing import create_ticket
from core.config import ESCALATION_THRESHOLD

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Create a Router. Think of it as a "mini FastAPI app" that groups related
# endpoints together. main.py will mount this router under /api/v1/chat.
# ---------------------------------------------------------------------------
router = APIRouter()


# ---------------------------------------------------------------------------
# MOCK RAG PIPELINE
# This function simulates what the real AI pipeline will do:
#   1. Take the user's question
#   2. Search through IT documents for relevant chunks (retrieval)
#   3. Feed those chunks + the question to an LLM (generation)
#   4. Return the answer, a confidence score, and the sources used
#
# For now, it uses simple keyword matching to return canned responses.
# This lets us test the ENTIRE flow (endpoint → confidence check → escalation)
# without needing the actual AI components to be ready.
# ---------------------------------------------------------------------------
def mock_rag_pipeline(query: str) -> dict:
    """
    Simulates the RAG pipeline. Returns a dict with:
        - answer (str)
        - confidence_score (float)
        - sources (list[str])
    """
    query_lower = query.lower()

    # --- Simulated knowledge base responses ---
    # Each "if" block represents a topic the system "knows" about.
    # High confidence = the system found a strong match in the documents.

    if "vpn" in query_lower or "remote access" in query_lower:
        return {
            "answer": (
                "To connect to the MDA VPN: "
                "1) Open the GlobalProtect client on your device. "
                "2) Enter the portal address: vpn.ms.gov. "
                "3) Log in with your state credentials. "
                "If you experience connection issues, ensure your "
                "client is updated to the latest version."
            ),
            "confidence_score": 0.92,
            "sources": ["VPN_Setup_Guide.pdf - Page 3", "Remote_Access_SOP.pdf - Section 2.1"],
        }

    if "password" in query_lower and "reset" in query_lower:
        return {
            "answer": (
                "To reset your password: "
                "1) Visit https://passwordreset.ms.gov. "
                "2) Enter your username and follow the verification steps. "
                "3) Create a new password meeting the complexity requirements "
                "(minimum 12 characters, at least one uppercase, one number, one special character). "
                "Note: This assistant cannot reset passwords directly."
            ),
            "confidence_score": 0.88,
            "sources": ["Password_Policy_2025.pdf - Section 4"],
        }

    if "email" in query_lower or "outlook" in query_lower:
        return {
            "answer": (
                "For common Outlook issues: "
                "1) Restart Outlook completely. "
                "2) Clear the Outlook cache (File → Account Settings → Data Files). "
                "3) Ensure your account profile is configured correctly. "
                "If the issue persists, contact IT support for account-level troubleshooting."
            ),
            "confidence_score": 0.85,
            "sources": ["Email_Troubleshooting_Guide.pdf - Page 7"],
        }

    if "printer" in query_lower or "print" in query_lower:
        return {
            "answer": (
                "To add a network printer: "
                "1) Open Settings → Printers & Scanners → Add a printer. "
                "2) Select 'The printer I want isn't listed'. "
                "3) Enter the printer's network path (e.g., \\\\printserver\\floor2-hp). "
                "Contact your floor admin if you don't know the printer path."
            ),
            "confidence_score": 0.80,
            "sources": ["Printer_Setup_Instructions.pdf"],
        }

    # --- LOW CONFIDENCE: Query doesn't match anything we "know" about ---
    # This triggers the escalation/ticketing workflow.
    return {
        "answer": (
            "I wasn't able to find a confident answer for your question "
            "in the current IT documentation. Your query has been escalated "
            "to the IT support team for manual review."
        ),
        "confidence_score": 0.35,
        "sources": [],
    }


# ---------------------------------------------------------------------------
# THE ACTUAL ENDPOINT
# ---------------------------------------------------------------------------
@router.post("/query", response_model=ChatResponse)
async def chat_query(request: ChatRequest):
    """
    Main chat endpoint. Accepts a user question, runs it through the
    (mock) RAG pipeline, and returns a grounded response.

    If the confidence score falls below the escalation threshold (0.70),
    a mock support ticket is automatically created.
    """
    logger.info("Received query from user '%s': %s", request.user_id, request.query)

    # Step 1: Run the query through the RAG pipeline
    rag_result = mock_rag_pipeline(request.query)

    answer = rag_result["answer"]
    confidence = rag_result["confidence_score"]
    sources = rag_result["sources"]

    # Step 2: Check confidence against the escalation threshold
    is_escalated = confidence < ESCALATION_THRESHOLD
    ticket_id = None

    if is_escalated:
        # Confidence is too low → create a support ticket
        logger.warning(
            "Low confidence (%.2f) for query from '%s'. Escalating to ticket system.",
            confidence, request.user_id
        )
        ticket = create_ticket(
            query=request.query,
            confidence_score=confidence,
            user_id=request.user_id,
        )
        ticket_id = ticket["ticket_id"]
    else:
        logger.info("Confident response (%.2f). No escalation needed.", confidence)

    # Step 3: Build and return the response
    return ChatResponse(
        answer=answer,
        confidence_score=confidence,
        sources=sources,
        is_escalated=is_escalated,
        ticket_id=ticket_id,
    )
