"""
Pydantic schemas for the Chat API.

These models act as a "contract" for the API:
  - ChatRequest:     defines what data the user MUST send for a chat query.
  - ChatResponse:    defines what data we WILL send back.
  - EscalateRequest: defines what data is needed to create a support ticket.
  - EscalateResponse: defines the ticket creation confirmation.

FastAPI uses these to:
  1. Automatically validate incoming JSON (reject bad requests early).
  2. Auto-generate interactive API docs at /docs.

CHANGES FROM ORIGINAL:
  - Added session_id to ChatRequest (for conversation continuity)
  - Added session_id to ChatResponse (so frontend can send it back next time)
  - Added citations field to ChatResponse (detailed source info)
  - Removed confidence_score from ChatResponse (internal metric, not user-facing)
  - Added needs_user_info to ChatResponse (triggers name/email collection)
  - Added intent to ChatResponse (GREETING, OFF_TOPIC, IT_HELPDESK)
  - Added EscalateRequest and EscalateResponse for ticket creation with user info
"""

from pydantic import BaseModel, Field
from typing import Optional


class ChatRequest(BaseModel):
    """
    The data a user sends when they ask the helpdesk a question.

    Example JSON body (first message — no session yet):
    {
        "query": "How do I reset my VPN password?",
        "user_id": "dikshant.aryal"
    }

    Example JSON body (follow-up message — with session):
    {
        "query": "Where is the field to enter my username?",
        "user_id": "dikshant.aryal",
        "session_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
    }
    """
    query: str = Field(
        ...,                          # '...' means this field is REQUIRED
        min_length=1,                 # Can't be an empty string
        description="The user's IT question in plain English.",
    )
    user_id: Optional[str] = Field(
        default="anonymous",
        description="Optional identifier for the user asking the question.",
    )
    session_id: Optional[str] = Field(
        default=None,
        description=(
            "Optional session ID to maintain conversation context. "
            "If not provided on the first message, the backend will generate one "
            "and return it in the response. Send it back with subsequent messages "
            "to maintain conversation continuity."
        ),
    )


class ChatResponse(BaseModel):
    """
    The data we send back after processing a query.

    Example JSON response (confident IT answer):
    {
        "answer": "To reset your VPN password, go to ...",
        "sources": ["VPN_Setup_Guide.pdf - Page 3"],
        "citations": [
            {"source": "VPN_Setup_Guide.pdf", "snippet": "To connect to VPN..."}
        ],
        "is_escalated": false,
        "ticket_id": null,
        "session_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
        "intent": "IT_HELPDESK",
        "needs_user_info": false
    }

    Example JSON response (low confidence — needs escalation):
    {
        "answer": "I wasn't able to find a confident answer...",
        "sources": [],
        "citations": [],
        "is_escalated": false,
        "ticket_id": null,
        "session_id": "a1b2c3d4-...",
        "intent": "IT_HELPDESK",
        "needs_user_info": true
    }

    NOTE: confidence_score is intentionally NOT included in the response.
    It's an internal metric used for escalation decisions, not something
    end users should see.
    """
    answer: str = Field(
        description="The AI-generated response grounded in IT documentation.",
    )
    sources: list[str] = Field(
        default=[],
        description="List of document source names that the answer was derived from.",
    )
    citations: list[dict] = Field(
        default=[],
        description=(
            "Detailed citation information including source name and text snippet "
            "for each retrieved document chunk."
        ),
    )
    is_escalated: bool = Field(
        default=False,
        description="True if the query was escalated to the ticketing system.",
    )
    ticket_id: Optional[str] = Field(
        default=None,
        description="The support ticket ID, only present if the query was escalated.",
    )
    session_id: Optional[str] = Field(
        default=None,
        description=(
            "The session ID for this conversation. Store this on the frontend "
            "and send it back with the next message to maintain context."
        ),
    )
    intent: str = Field(
        default="IT_HELPDESK",
        description=(
            "The classified intent of the user's message. "
            "One of: GREETING, OFF_TOPIC, IT_HELPDESK."
        ),
    )
    needs_user_info: bool = Field(
        default=False,
        description=(
            "True when the system needs the user's name and email to create "
            "a support ticket. The frontend should show a form to collect this info "
            "and then call the /escalate endpoint."
        ),
    )


class EscalateRequest(BaseModel):
    """
    The data sent when the user provides their contact info for ticket creation.

    This is called AFTER the chat endpoint returns needs_user_info=true.
    The frontend collects the user's name and email, then sends this request
    to create the actual support ticket.

    Example JSON body:
    {
        "query": "My monitor has a weird purple tint",
        "session_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
        "user_id": "test-user",
        "user_name": "John Doe",
        "user_email": "john.doe@ms.gov"
    }
    """
    query: str = Field(
        ...,
        min_length=1,
        description="The original question that needs human support.",
    )
    session_id: str = Field(
        ...,
        description="The session ID from the chat conversation.",
    )
    user_id: str = Field(
        default="anonymous",
        description="The identifier of the user creating the ticket.",
    )
    user_name: str = Field(
        ...,
        min_length=1,
        description="The user's full name for the support ticket.",
    )
    user_email: str = Field(
        ...,
        min_length=1,
        description="The user's email address for follow-up communication.",
    )


class EscalateResponse(BaseModel):
    """
    Confirmation that a support ticket was created.

    Example JSON response:
    {
        "ticket_id": "TKT-0003",
        "message": "Your support ticket TKT-0003 has been created...",
        "user_name": "John Doe",
        "user_email": "john.doe@ms.gov"
    }
    """
    ticket_id: str = Field(
        description="The unique ID of the created support ticket.",
    )
    message: str = Field(
        description="A confirmation message to display to the user.",
    )
    user_name: str = Field(
        description="The user's name (echoed back for confirmation).",
    )
    user_email: str = Field(
        description="The user's email (echoed back for confirmation).",
    )
