"""
Mock Ticketing Service for the MDA Helpdesk PoC.

PURPOSE:
    When the AI assistant isn't confident enough in its answer (confidence < threshold),
    we "escalate" the query by creating a support ticket. In production, this would
    call a real ticketing system's API (like ServiceNow or osTicket). For our PoC,
    we simulate this by storing tickets in a simple in-memory Python list.

HOW IT CONNECTS:
    chat.py /escalate endpoint  --(calls)--> create_ticket()  --(stores into)--> _ticket_store
    tickets.py endpoint --(calls)--> get_all_tickets() --(reads from)--> _ticket_store

CHANGES:
    - create_ticket() now accepts user_name and user_email parameters
    - These are collected from the frontend BEFORE ticket creation
    - Removed confidence_score from the ticket (internal metric)
    - Added user_name and user_email to the ticket dict

WHY IN-MEMORY?
    It's the simplest approach for a demo. Tickets disappear when you restart the server,
    which is fine for a PoC. If you ever need persistence, you'd swap _ticket_store
    with a database call — the rest of the code stays the same.
"""
from core.config import ESCALATION_THRESHOLD
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# The "database" — just a plain Python list that lives in server memory.
# Every ticket is a dictionary stored here.
# ---------------------------------------------------------------------------
_ticket_store: list[dict] = []

# A simple counter to generate unique ticket IDs like TKT-001, TKT-002, etc.
_ticket_counter: int = 0


def create_ticket(
    query: str,
    user_id: str = "anonymous",
    user_name: str = "",
    user_email: str = "",
    confidence_score: float | None = None,
    conversation_history: str = "",
    issue_statement: str = "",
) -> dict:
    """
    Create a new mock support ticket.

    Args:
        query:                The user's original question that the AI couldn't answer confidently.
        user_id:              Who asked the question (internal identifier).
        user_name:            The user's full name (collected from the frontend form).
        user_email:           The user's email address for follow-up (collected from the frontend form).
        confidence_score:     Optional — the AI's confidence (0.0–1.0). Kept for internal/admin use
                              but NOT shown to the end user.
        conversation_history: Full transcript of the chat session to give the human agent context.

    Returns:
        A dictionary representing the created ticket (with its unique ID).
    """
    global _ticket_counter
    _ticket_counter += 1

    ticket = {
        "ticket_id": f"TKT-{_ticket_counter:04d}",    # e.g., TKT-0001, TKT-0002
        "status": "open",
        "user_id": user_id,
        "user_name": user_name,
        "user_email": user_email,
        "query": query,
        "conversation_history": conversation_history,
        "issue_statement": issue_statement,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    # Include confidence_score only if provided (for admin/internal dashboard)
    if confidence_score is not None:
        ticket["confidence_score"] = confidence_score

    _ticket_store.append(ticket)

    logger.info(
        "Ticket created: %s | User: %s (%s) | Email: %s",
        ticket["ticket_id"], user_name or user_id, user_id, user_email or "N/A"
    )

    return ticket


def get_all_tickets() -> list[dict]:
    """Return all tickets currently in the store."""
    return _ticket_store


def get_ticket_by_id(ticket_id: str) -> dict | None:
    """
    Look up a single ticket by its ID (e.g., 'TKT-0001').
    Returns the ticket dict if found, or None.
    """
    for ticket in _ticket_store:
        if ticket["ticket_id"] == ticket_id:
            return ticket
    return None


MAX_TICKETS_PER_USER = 10


def has_open_ticket(user_id: str) -> bool:
    """
    Check if a user already has a ticket with an 'open' status.
    Returns True if they do, False otherwise.
    """
    if user_id == "anonymous":
        return False
        
    for ticket in _ticket_store:
        if ticket.get("user_id") == user_id and ticket.get("status") == "open":
            return True
    return False


def get_open_tickets(user_id: str) -> list[dict]:
    """
    Return a list of all 'open' tickets for a given user.
    Used by pipeline.py to check ticket limits and detect duplicates.
    """
    if user_id == "anonymous":
        return []
        
    return [ticket for ticket in _ticket_store if ticket.get("user_id") == user_id and ticket.get("status") == "open"]
