"""
Chat API Router — the main endpoint users interact with.

HOW THIS FILE FITS IN THE SYSTEM:
    main.py  --(mounts this router at /api/v1/chat)--> chat.py

ENDPOINTS:
    POST /api/v1/chat/query
        → Takes a user question, classifies intent, runs RAG if needed
        → Returns answer (without confidence score — that's internal only)
        → If confidence is low, returns needs_user_info=true

    POST /api/v1/chat/escalate
        → Takes user's name + email + the original query
        → Creates a support ticket with contact info attached
        → Returns ticket ID and confirmation message

FLOW FOR LOW-CONFIDENCE ANSWERS:
    1. User sends question → /query
    2. Pipeline classifies as IT_HELPDESK, runs RAG, confidence < 0.70
    3. Response includes needs_user_info=true
    4. Frontend shows a form to collect name + email
    5. User fills form → frontend calls /escalate
    6. Ticket is created with real contact info
    7. User sees "Your ticket TKT-XXXX has been created"
"""

import logging
import os
import io
import boto3
from fastapi import APIRouter, HTTPException
from docx import Document

from api.schemas import ChatRequest, ChatResponse, EscalateRequest, EscalateResponse
from rag import pipeline
from rag.pipeline import reset_clarification_count
from services.ticketing import create_ticket

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Create a Router. Think of it as a "mini FastAPI app" that groups related
# endpoints together. main.py will mount this router under /api/v1/chat.
# ---------------------------------------------------------------------------
router = APIRouter()


@router.post("/query", response_model=ChatResponse)
async def chat_query(request: ChatRequest):
    """
    Main chat endpoint. Accepts a user question, classifies intent,
    and runs the RAG pipeline if it's an IT question.

    The pipeline handles:
      - Intent classification (GREETING / OFF_TOPIC / IT_HELPDESK)
      - Conversation memory (via session_id)
      - OpenSearch vector search (finding relevant documents)
      - Bedrock LLM generation (creating the answer)
      - Confidence scoring (determining answer quality)

    If the intent is GREETING or OFF_TOPIC, the response is instant
    (no RAG pipeline, no ticket, no wasted API calls).

    If the intent is IT_HELPDESK and confidence is low, the response
    includes needs_user_info=true so the frontend can collect name/email.
    """
    logger.info(
        "Received query from user '%s' (session=%s): %s",
        request.user_id,
        request.session_id or "new",
        request.query,
    )

    # Step 1: Run the query through the RAG pipeline
    # (which now includes intent classification as its first step)
    try:
        rag_result = pipeline.ask(
            query=request.query,
            session_id=request.session_id,
            user_id=request.user_id,
        )
    except RuntimeError as e:
        # Pipeline not initialized
        logger.error("Pipeline error: %s", e)
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        # AWS credential errors, OpenSearch connection errors, etc.
        error_msg = str(e)
        logger.error("RAG pipeline failed: %s", error_msg)

        # Check for common AWS credential issues
        if "security token" in error_msg.lower() or "credential" in error_msg.lower():
            raise HTTPException(
                status_code=503,
                detail="AWS credentials have expired. Please refresh your session token in .env and restart the server.",
            )
        raise HTTPException(
            status_code=500,
            detail=f"An error occurred processing your question: {error_msg}",
        )

    # Step 2: Log based on intent and confidence
    if rag_result.intent != "IT_HELPDESK":
        logger.info(
            "Non-IT intent (%s) for query from '%s'. No pipeline needed.",
            rag_result.intent, request.user_id,
        )
    elif rag_result.needs_user_info:
        logger.warning(
            "Low confidence for IT query from '%s'. Requesting user info for escalation.",
            request.user_id,
        )
    else:
        logger.info(
            "Confident response for IT query from '%s'. No escalation needed.",
            request.user_id,
        )

    # Step 3: Build source list (just the source names)
    sources = [c["source"] for c in rag_result.citations]

    # Step 4: Build and return the response
    # NOTE: confidence_score is NOT included in the response.
    # It's an internal metric — users should never see it.
    return ChatResponse(
        answer=rag_result.answer,
        sources=sources,
        citations=rag_result.citations,
        is_escalated=rag_result.escalated,
        ticket_id=None,
        session_id=rag_result.session_id,
        intent=rag_result.intent,
        needs_user_info=rag_result.needs_user_info,
    )


@router.post("/escalate", response_model=EscalateResponse)
async def escalate_query(request: EscalateRequest):
    """
    Create a support ticket after the user provides their contact info.

    This endpoint is called by the frontend AFTER:
      1. The /query endpoint returned needs_user_info=true
      2. The frontend showed a form to collect name + email
      3. The user filled in the form and clicked submit

    Now we create the actual ticket with the user's contact info.
    """
    logger.info(
        "Escalation request: user='%s' email='%s' query='%s'",
        request.user_name, request.user_email, request.query[:60],
    )

    try:
        # Fetch conversation history to attach to the ticket
        # So the human agent knows what the bot and user already tried
        history_objs = pipeline._memory.get_history(request.session_id)
        conversation_history = "\n".join(
            f"{'User' if m.role == 'user' else 'Assistant'}: {m.content}"
            for m in history_objs
        )

        # Get the issue statement if we saved it during the pipeline run
        issue_statement = pipeline._pending_issue_statements.pop(request.session_id, "")

        # Create the ticket with user contact info and chat history
        ticket = create_ticket(
            query=request.query,
            user_id=request.user_id,
            user_name=request.user_name,
            user_email=request.user_email,
            conversation_history=conversation_history,
            issue_statement=issue_statement,
        )

        ticket_id = ticket["ticket_id"]

        confirmation_message = (
            f"Your support ticket {ticket_id} has been created. "
            f"A member of the IT team will reach out to you at {request.user_email}. "
            f"Typical response time is within 4 business hours."
        )

        logger.info("Ticket %s created for user '%s'", ticket_id, request.user_name)

        # Reset the clarification counter so future conversations
        # in this session don't immediately escalate again
        reset_clarification_count(request.session_id)

        return EscalateResponse(
            ticket_id=ticket_id,
            message=confirmation_message,
            user_name=request.user_name,
            user_email=request.user_email,
        )

    except Exception as e:
        logger.error("Failed to create escalation ticket: %s", e, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail="Failed to create support ticket. Please try again or contact IT support directly.",
        )


@router.get("/document/{filename}")
async def get_raw_document(filename: str):
    """
    Fetch the original raw document text locally from the raw folder.
    """
    logger.info("--- DOCUMENT FETCH START ---")
    logger.info("Requested filename: %s", filename)
    
    base_name = os.path.splitext(filename)[0]
    
    script_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.dirname(os.path.dirname(script_dir))
    
    # Define search directories based on user feedback and system discovery
    search_dirs = [
        # 1. Standard repo locations
        os.path.join(project_root, "backend", "data_manage", "data", "raw"),
        os.path.join(project_root, "data", "raw"),
        os.path.join(project_root, "backend", "data", "raw"),
        # 2. Known location on this specific machine
        "/home/sujjal-chapagain/Documents/ITS_PROJECT/Fw_ MDA IT Helpdesk Files",
        # 3. Relative to project root
        os.path.join(project_root, "backend", "data_manage", "raw"),
    ]
    
    file_path = None
    # Optimized search: only check if files exist, avoid expensive os.listdir
    for directory in search_dirs:
        if not os.path.exists(directory):
            continue
        for ext in [".docx", ".pdf", ".txt"]:
            target = os.path.join(directory, f"{base_name}{ext}")
            if os.path.exists(target):
                file_path = target
                break
        if file_path: break

    if not file_path:
        logger.error("Document '%s' NOT FOUND. Searched in: %s", base_name, search_dirs)
        raise HTTPException(
            status_code=404, 
            detail=f"File '{base_name}' not found. Please ensure it is in one of the searched directories."
        )

    logger.info("SUCCESS: Found document at: %s", file_path)
    try:
        if file_path.lower().endswith(".docx"):
            doc = Document(file_path)
            full_text = []
            for para in doc.paragraphs:
                if para.text.strip():
                    full_text.append(para.text)
            return {"content": "\n\n".join(full_text)}
        else:
            with open(file_path, "r", encoding="utf-8") as f:
                return {"content": f.read()}
    except Exception as e:
        logger.error("Error fetching/parsing document %s: %s", file_path, e)
        raise HTTPException(status_code=500, detail="Error parsing document.")
