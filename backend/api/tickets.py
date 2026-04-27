"""
Tickets API Router — lets you view escalated tickets.

HOW THIS FILE FITS IN THE SYSTEM:
    main.py  --(mounts this router at /api/v1/tickets)--> tickets.py

    This is a READ-ONLY API. Tickets are CREATED by the chat endpoint
    (when confidence is low). This router just lets you VIEW them.
    
    Think of it like this:
      - chat.py is the "front door" where questions come in
      - tickets.py is the "admin dashboard" where you check escalations
"""

import logging
from fastapi import APIRouter, HTTPException

from services.ticketing import get_all_tickets, get_ticket_by_id

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/")
async def list_tickets():
    """
    Returns ALL mock tickets that have been created during this server session.
    Useful for checking which queries were escalated.
    """
    tickets = get_all_tickets()
    logger.info("Tickets listing requested. Returning %d ticket(s).", len(tickets))
    return {
        "total": len(tickets),
        "tickets": tickets,
    }


@router.get("/{ticket_id}")
async def get_ticket(ticket_id: str):
    """
    Look up a single ticket by ID (e.g., TKT-0001).
    Returns 404 if the ticket doesn't exist.
    """
    ticket = get_ticket_by_id(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail=f"Ticket '{ticket_id}' not found.")
    return ticket
