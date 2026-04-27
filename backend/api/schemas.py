"""
Pydantic schemas for the Chat API.

These models act as a "contract" for the API:
  - ChatRequest:  defines what data the user MUST send to us.
  - ChatResponse: defines what data we WILL send back.

FastAPI uses these to:
  1. Automatically validate incoming JSON (reject bad requests early).
  2. Auto-generate interactive API docs at /docs.
"""

from pydantic import BaseModel, Field
from typing import Optional


class ChatRequest(BaseModel):
    """
    The data a user sends when they ask the helpdesk a question.
    
    Example JSON body:
    {
        "query": "How do I reset my VPN password?",
        "user_id": "dikshant.aryal"
    }
    """
    query: str = Field(
        ...,                          # '...' means this field is REQUIRED
        min_length=1,                 # Can't be an empty string
        description="The user's IT question in plain English."
    )
    user_id: Optional[str] = Field(
        default="anonymous",
        description="Optional identifier for the user asking the question."
    )


class ChatResponse(BaseModel):
    """
    The data we send back after processing a query.
    
    Example JSON response:
    {
        "answer": "To reset your VPN password, go to ...",
        "confidence_score": 0.92,
        "sources": ["VPN_Setup_Guide.pdf - Page 3"],
        "is_escalated": false,
        "ticket_id": null
    }
    """
    answer: str = Field(
        description="The AI-generated response grounded in IT documentation."
    )
    confidence_score: float = Field(
        description="How confident the system is in this answer (0.0 to 1.0)."
    )
    sources: list[str] = Field(
        default=[],
        description="List of document sources that the answer was derived from."
    )
    is_escalated: bool = Field(
        default=False,
        description="True if the query was escalated to the ticketing system."
    )
    ticket_id: Optional[str] = Field(
        default=None,
        description="The mock ticket ID, only present if the query was escalated."
    )
