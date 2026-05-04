"""
RAG Pipeline — the main orchestrator that ties everything together.

This is the ONLY file that the rest of the backend needs to interact with.
The API layer (chat.py) calls pipeline.ask() and gets back a complete response.
It doesn't need to know about OpenSearch, embeddings, or prompt engineering.

FLOW (updated with intent classification + clarifying conversation):
    1. Get or create a session (for conversation memory)
    2. Load conversation history for this session
    3. Classify the user's intent (GREETING / OFF_TOPIC / IT_HELPDESK)
       - If GREETING or OFF_TOPIC → return canned response immediately
       - If IT_HELPDESK → continue with the full pipeline
    4. Search OpenSearch for relevant document chunks
    5. Call the LLM with history + chunks + question
    6. Compute confidence score
    7. If confidence is low:
       a. Check how many times we've had low confidence in this session
       b. If < MAX_CLARIFICATION_ATTEMPTS → ask a clarifying question
       c. If >= MAX_CLARIFICATION_ATTEMPTS → escalate (ask for name/email)
    8. Save this Q&A exchange to session memory
    9. Package everything into a RAGResponse and return it

INITIALIZATION:
    Call pipeline.initialize() once at server startup to create the
    Retriever and Memory instances. These are reused across all requests.
"""

import logging
from dataclasses import dataclass
from typing import Optional

from .confidence import build_ticket, compute_confidence, should_escalate
from .intent import classify_intent
from .llm import call_llm, generate_clarification, reformulate_query, generate_issue_statement, is_duplicate_issue
from .memory import ConversationMemory
from .retriever import Retriever, RetrievedChunk
from services.ticketing import get_open_tickets, MAX_TICKETS_PER_USER

logger = logging.getLogger(__name__)

# How many document chunks to retrieve from OpenSearch per query
TOP_K = 5

# ---------------------------------------------------------------------------
# MAX_CLARIFICATION_ATTEMPTS — how many times the bot will ask clarifying
# questions before giving up and escalating to a human agent.
#
# The flow is:
#   Attempt 1: "Can you describe your problem in more detail?"
#   Attempt 2: "Is it related to (a) VPN, (b) email, or (c) printing?"
#   Attempt 3: "What specific error message or device are you seeing?"
#   After 3 failed attempts → "Let me connect you with a human agent."
#
# WHY 3?
#   - Too few (1): feels like the bot gave up too quickly
#   - Too many (5+): feels like the bot is wasting the user's time
#   - 3 is the sweet spot — enough to try, not enough to annoy
# ---------------------------------------------------------------------------
MAX_CLARIFICATION_ATTEMPTS = 3

# Module-level singletons — created once at startup, reused for every request
_retriever: Optional[Retriever] = None
_memory: Optional[ConversationMemory] = None

# Tracks consecutive low-confidence attempts per session.
# Key: session_id, Value: number of consecutive low-confidence responses.
# When a high-confidence response is given, the counter resets to 0.
# This is separate from ConversationMemory because it's pipeline-specific state.
_clarification_counts: dict[str, int] = {}

# Temporarily stores the generated issue statement during escalation
# so the /escalate endpoint can use it when creating the ticket.
_pending_issue_statements: dict[str, str] = {}


@dataclass
class RAGResponse:
    """
    The complete response returned to the API layer.

    This is the "contract" between the RAG system and the API.
    The API layer doesn't need to understand HOW any of these values
    were computed — it just reads them and sends them to the frontend.

    Attributes:
        answer:           The LLM-generated answer text with citations
        citations:        List of source documents used (source name + snippet)
        confidence_score: How confident the system is (0.0 to 1.0) — internal only
        escalated:        True if a support ticket was created
        ticket:           Ticket details if escalated, None otherwise
        session_id:       The session ID for this conversation thread
        intent:           The classified intent (GREETING, OFF_TOPIC, IT_HELPDESK)
        needs_user_info:  True when confidence is low AND we've exhausted
                          clarification attempts — need name/email for ticket
    """
    answer: str
    citations: list[dict]
    confidence_score: float
    escalated: bool
    ticket: Optional[dict]
    session_id: str
    intent: str = "IT_HELPDESK"
    needs_user_info: bool = False


def initialize() -> bool:
    """
    Initialize the RAG pipeline. Called ONCE when the server starts.

    Creates:
      - A Retriever instance (connects to Bedrock + OpenSearch)
      - A ConversationMemory instance (empty in-memory store)

    Returns:
        True if initialization succeeded, False if something went wrong.

    Why this exists:
        We want to create these expensive objects (AWS clients, connections)
        once at startup, not on every single request. This saves time and
        avoids connection limits.
    """
    global _retriever, _memory

    try:
        _retriever = Retriever()
        _memory = ConversationMemory()
        logger.info("RAG pipeline initialized successfully.")
        return True
    except Exception as e:
        logger.error("RAG pipeline initialization failed: %s", e, exc_info=True)
        return False


def check_ticket_creation_eligibility(user_id: str, session_id: str, query: str) -> tuple[bool, str]:
    """
    Check if the user is eligible to create a ticket.
    Validates against the maximum ticket limit and checks for duplicate issues.
    """
    open_tickets = get_open_tickets(user_id)
    if len(open_tickets) >= MAX_TICKETS_PER_USER:
        return False, (
            "You have reached the maximum limit of 10 open support tickets with our IT team. "
            "We are actively working on them and will reach out to you soon. "
            "We cannot create more tickets for you at this time."
        )
        
    history = _memory.get_history(session_id)
    issue_statement = generate_issue_statement(history, query)
    _pending_issue_statements[session_id] = issue_statement
    
    existing_issues = [t.get("issue_statement") for t in open_tickets if t.get("issue_statement")]
    if existing_issues and is_duplicate_issue(issue_statement, existing_issues):
        return False, (
            "You already have an open support ticket for this specific issue. "
            "We are actively working on it and will reach out to you soon. "
            "We cannot create duplicate tickets at this time."
        )
        
    return True, ""


def _implies_escalation(answer: str) -> bool:
    """
    Check if the LLM's generated answer implies the user needs to contact support.
    If the document explicitly says "call the helpdesk", the LLM will say it,
    but we want the bot to automatically offer to create a ticket instead of
    stranding the user.
    """
    lower_ans = answer.lower()
    keywords = [
        "contact the it helpdesk",
        "contact the mda it helpdesk",
        "contact the mississippi department",
        "reach out to your internal it support",
        "contact your internal it support",
        "contact it support",
        "i don't have the ability to create tickets",
        "i don't have enough information",
    ]
    return any(kw in lower_ans for kw in keywords)


def ask(query: str, session_id: str | None = None, user_id: str = "anonymous") -> RAGResponse:
    """
    Run the full RAG pipeline for a user query.

    This is the main entry point. The API layer calls this with the user's
    question and (optionally) their session_id. Everything else happens
    automatically.

    NEW: Before running the expensive pipeline, we classify the user's
    intent. Greetings and off-topic messages get instant responses without
    touching OpenSearch or the full LLM pipeline.

    CLARIFYING CONVERSATION: When confidence is low, instead of immediately
    escalating, the bot asks clarifying questions (up to MAX_CLARIFICATION_ATTEMPTS
    times). Only after exhausting those attempts does it ask for user info
    to create a ticket.

    Args:
        query:      The user's question in plain text
        session_id: Optional session ID for conversation continuity.
                    If None, a new session is created.

    Returns:
        A RAGResponse with the answer, confidence, citations, and session info.

    Raises:
        RuntimeError: If the pipeline hasn't been initialized yet.
    """
    if _retriever is None or _memory is None:
        raise RuntimeError(
            "RAG pipeline not initialized. Call pipeline.initialize() first."
        )

    # Step 1: Get or create the conversation session
    session_id = _memory.get_or_create_session(session_id)

    # Step 2: Load conversation history for this session
    history = _memory.get_history(session_id)

    # Step 3: Classify intent ON EVERY TURN
    # ─────────────────────────────────────────────────────────────
    # We pass `history` to the classifier so it understands context.
    # Without history, if a user replies "b" to a multiple-choice question,
    # the classifier thinks it's OFF_TOPIC. With history, it knows it's IT_HELPDESK.
    # We also check for ESCALATION intent to handle explicit ticket requests.
    # ─────────────────────────────────────────────────────────────
    intent_result = classify_intent(query, history)

    if intent_result.intent == "ESCALATION":
        logger.info("Intent=ESCALATION for query='%s' — triggering ticketing", query[:40])
        
        # 1. Prevent exceeding ticket limit or duplicate tickets
        is_eligible, notice = check_ticket_creation_eligibility(user_id, session_id, query)
        if not is_eligible:
            _memory.add_user_message(session_id, query)
            _memory.add_assistant_message(session_id, notice)
            return RAGResponse(
                answer=notice, citations=[], confidence_score=1.0,
                escalated=False, ticket=None, session_id=session_id,
                intent="ESCALATION", needs_user_info=False,
            )

        # 2. Prevent premature escalation (just starting with frustration)
        if not history:
            notice = (
                "I understand you are frustrated. Could you please describe the IT issue "
                "you are facing so I can assist you or escalate it to our support team?"
            )
            _memory.add_user_message(session_id, query)
            _memory.add_assistant_message(session_id, notice)
            return RAGResponse(
                answer=notice, citations=[], confidence_score=1.0,
                escalated=False, ticket=None, session_id=session_id,
                intent="ESCALATION", needs_user_info=False,
            )
        
        # 3. Standard Escalation
        escalation_notice = (
            "I understand you'd like to escalate this issue or speak with a human. "
            "Let me connect you with an IT agent who can help.\n\n"
            "Please provide your name and email below so we can create a support ticket for you."
        )
        
        _memory.add_user_message(session_id, query)
        _memory.add_assistant_message(session_id, escalation_notice)

        return RAGResponse(
            answer=escalation_notice,
            citations=[],
            confidence_score=1.0,
            escalated=False,
            ticket=None,
            session_id=session_id,
            intent="ESCALATION",
            needs_user_info=True,
        )

    if intent_result.intent == "GREETING":
        logger.info("Intent=GREETING for query='%s' — returning canned response", query[:40])

        _memory.add_user_message(session_id, query)
        _memory.add_assistant_message(session_id, intent_result.response)

        return RAGResponse(
            answer=intent_result.response,
            citations=[],
            confidence_score=1.0,
            escalated=False,
            ticket=None,
            session_id=session_id,
            intent="GREETING",
            needs_user_info=False,
        )

    if intent_result.intent == "OFF_TOPIC":
        logger.info("Intent=OFF_TOPIC for query='%s' — returning redirect", query[:40])

        _memory.add_user_message(session_id, query)
        _memory.add_assistant_message(session_id, intent_result.response)

        return RAGResponse(
            answer=intent_result.response,
            citations=[],
            confidence_score=1.0,
            escalated=False,
            ticket=None,
            session_id=session_id,
            intent="OFF_TOPIC",
            needs_user_info=False,
        )

    # ── Intent is IT_HELPDESK → run the full RAG pipeline ────────────────────────────

    # Step 4: Save the user's current question to memory
    _memory.add_user_message(session_id, query)

    # Step 4b: REFORMULATE the query for better search results
    # If this is a follow-up message (e.g., "my laptop" after asking about
    # password reset), we rewrite it into a standalone question:
    #   "my laptop" → "How do I reset my password on my laptop?"
    # This gives OpenSearch a much better query to search with.
    # We keep the ORIGINAL query for the LLM prompt (it has conversation history).
    search_query = reformulate_query(query, history)

    # Step 5: Search OpenSearch for relevant document chunks
    # We use search_query (reformulated) instead of query (raw follow-up)
    retrieved: list[RetrievedChunk] = _retriever.search(search_query, top_k=TOP_K)

    # Step 6: Generate an answer using the LLM
    # We pass the ORIGINAL query here (not reformulated) because the LLM
    # also gets the conversation history and can understand the follow-up in context
    answer, llm_self_score = call_llm(query, retrieved, history)

    # Step 7: Compute confidence score and check for escalation
    confidence = compute_confidence(retrieved, llm_self_score, answer, top_k=TOP_K)
    needs_escalation = should_escalate(confidence)
    
    # Check if the LLM's answer itself implies the user should contact IT
    implies_esc = _implies_escalation(answer)

    # Step 8: Handle low confidence or out of scope queries
    # Ticketing should be driven by confidence score OR if the LLM states it cannot help.
    needs_user_info = False
    if needs_escalation or implies_esc:
        # Get current clarification count for this session
        current_count = _clarification_counts.get(session_id, 0)
        
        # If confidence is low AND the answer explicitly tells them to call support,
        # we can skip clarification and immediately offer the ticket form.
        if implies_esc:
            current_count = MAX_CLARIFICATION_ATTEMPTS + 1
        else:
            current_count += 1
            
        _clarification_counts[session_id] = current_count

        if current_count <= MAX_CLARIFICATION_ATTEMPTS:
            # ── CLARIFICATION MODE ──
            # Generate a clarifying question instead of escalating.
            # The bot asks the user to provide more detail about their issue.
            clarification = generate_clarification(
                query=query,
                retrieved=retrieved,
                history=_memory.get_history(session_id),  # Includes the current Q
                attempt_number=current_count,
            )

            logger.info(
                "Low confidence (%.4f) — asking clarification (%d/%d) for query='%s'",
                confidence, current_count, MAX_CLARIFICATION_ATTEMPTS, query[:60],
            )

            # Save the clarification to memory so the next turn has context
            _memory.add_assistant_message(session_id, clarification)

            # Build citation list (still useful for context)
            citations = [
                {"source": r.chunk.source, "snippet": r.chunk.content}
                for r in retrieved
            ]

            return RAGResponse(
                answer=clarification,
                citations=citations,
                confidence_score=confidence,
                escalated=False,
                ticket=None,
                session_id=session_id,
                intent="IT_HELPDESK",
                needs_user_info=False,  # Not yet — still trying to clarify
            )
        else:
            # ── ESCALATION MODE ──
            # Check for ticket limits and duplicate issues
            is_eligible, escalation_notice = check_ticket_creation_eligibility(user_id, session_id, query)
            if not is_eligible:
                needs_user_info = False
            else:
                needs_user_info = True
                escalation_notice = (
                    "I've tried my best but I'm not able to find the right answer "
                    "for your issue in our documentation. Let me connect you with "
                    "a human IT agent who can help.\n\n"
                    "Please provide your name and email below so we can create "
                    "a support ticket for you."
                )

            # Include the LLM's best-effort answer if it's substantive
            if answer and "I don't have enough information" not in answer.lower():
                full_answer = (
                    f"{answer}\n\n---\n\n"
                    f"⚠️ {escalation_notice}"
                )
            else:
                full_answer = escalation_notice

            logger.warning(
                "Exhausted %d clarification attempts for session=%s. Escalating.",
                MAX_CLARIFICATION_ATTEMPTS, session_id[:8],
            )

            answer = full_answer
    else:
        # ── HIGH CONFIDENCE ──
        # Good answer! Reset the clarification counter for this session.
        # If the user had been going back and forth with low-confidence
        # questions, but now asks something we CAN answer, reset the counter.
        if session_id in _clarification_counts:
            logger.info(
                "High confidence response — resetting clarification counter "
                "for session=%s (was at %d)",
                session_id[:8], _clarification_counts[session_id],
            )
            _clarification_counts[session_id] = 0

    # Step 9: Save the assistant's response to memory
    _memory.add_assistant_message(session_id, answer)

    # Step 10: Build citation list for the response
    citations = [
        {"source": r.chunk.source, "snippet": r.chunk.content}
        for r in retrieved
    ]

    logger.info(
        "query='%s' session=%s confidence=%.4f needs_user_info=%s intent=%s clarification_count=%d",
        query[:60], session_id[:8], confidence, needs_user_info, "IT_HELPDESK",
        _clarification_counts.get(session_id, 0),
    )

    # Step 11: Package everything and return
    return RAGResponse(
        answer=answer,
        citations=citations,
        confidence_score=confidence,
        escalated=False,
        ticket=None,
        session_id=session_id,
        intent="IT_HELPDESK",
        needs_user_info=needs_user_info,
    )


def reset_clarification_count(session_id: str) -> None:
    """
    Reset the clarification counter for a session.

    Called when a ticket is successfully created via /escalate,
    so the next conversation in this session starts fresh.
    """
    if session_id in _clarification_counts:
        del _clarification_counts[session_id]
        logger.info("Reset clarification counter for session=%s", session_id[:8])
