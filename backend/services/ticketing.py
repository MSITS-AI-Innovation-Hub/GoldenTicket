"""
Mock Ticketing Service for the MDA Helpdesk PoC.

PURPOSE:
    When the AI assistant isn't confident enough in its answer (confidence < threshold),
    we "escalate" the query by creating a support ticket. In production, this would
    call a real ticketing system's API (like ServiceNow or osTicket). For our PoC,
    we simulate this by storing tickets in a simple in-memory Python list.

HOW IT CONNECTS:
    chat.py endpoint  --(calls)--> create_ticket()  --(stores into)--> _ticket_store
    tickets.py endpoint --(calls)--> get_all_tickets() --(reads from)--> _ticket_store

WHY IN-MEMORY?
    It's the simplest approach for a demo. Tickets disappear when you restart the server,
    which is fine for a PoC. If you ever need persistence, you'd swap _ticket_store
    with a database call — the rest of the code stays the same.
"""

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

# The confidence threshold: if the AI's confidence is BELOW this number,
# we create a ticket. You can tune this value later.
ESCALATION_THRESHOLD: float = 0.70


def create_ticket(query: str, confidence_score: float, user_id: str = "anonymous") -> dict:
    """
    Create a new mock support ticket.

    Args:
        query:            The user's original question that the AI couldn't answer confidently.
        confidence_score: The AI's confidence (0.0–1.0). We store this so a human reviewer
                          can see HOW uncertain the AI was.
        user_id:          Who asked the question.

    Returns:
        A dictionary representing the created ticket (with its unique ID).
    """
    global _ticket_counter
    _ticket_counter += 1

    ticket = {
        "ticket_id": f"TKT-{_ticket_counter:04d}",    # e.g., TKT-0001, TKT-0002
        "status": "open",
        "user_id": user_id,
        "query": query,
        "confidence_score": confidence_score,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    _ticket_store.append(ticket)

    logger.info(
        "Ticket created: %s | User: %s | Confidence: %.2f",
        ticket["ticket_id"], user_id, confidence_score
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
