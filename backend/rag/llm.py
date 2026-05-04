"""
LLM — calls Amazon Bedrock (Nova Lite) with a carefully constructed prompt
that includes conversation history, retrieved document chunks, and the
current question. Returns the answer text plus a self-reported confidence score.

PROMPT STRUCTURE (what the LLM actually sees):
    ┌──────────────────────────────────────────┐
    │ SYSTEM PROMPT                             │
    │ "You are an IT Helpdesk Assistant..."     │
    ├──────────────────────────────────────────┤
    │ USER MESSAGE                              │
    │                                           │
    │ Conversation history:                     │
    │   User: I want to reset my password       │
    │   Assistant: Go to passwordreset.ms.gov...│
    │                                           │
    │ Context documents:                        │
    │   [1] Source: Password_Policy.pdf          │
    │       To reset your password...           │
    │                                           │
    │ Current question: Where is the field?     │
    └──────────────────────────────────────────┘

WHY THIS ORDER MATTERS:
    1. System prompt sets the rules (always answer from context, cite sources)
    2. Conversation history gives the LLM memory of what was discussed before
    3. Context documents are the actual evidence to answer from
    4. Current question is what we need answered right now

    By putting history BEFORE context, the LLM can use the history to
    understand ambiguous questions ("where is the field?" → password field)
    while still grounding its answer in the retrieved documents.
"""

import logging
import os
from typing import Optional

from langchain_aws import ChatBedrock
from langchain_core.messages import HumanMessage, SystemMessage

from .memory import Message
from .retriever import RetrievedChunk

logger = logging.getLogger(__name__)

DEFAULT_MODEL_ID = "us.amazon.nova-lite-v1:0"

# ---------------------------------------------------------------------------
# SYSTEM PROMPT — this is the most important piece of prompt engineering.
# It defines the LLM's personality and strict rules.
#
# Key rules enforced:
#   1. Answer ONLY from provided context (no hallucination)
#   2. MUST cite sources using [1], [2] etc.
#   3. If not enough info, say so clearly — don't guess
#   4. Never expose sensitive data (passwords, credentials)
#   5. Use conversation history to understand follow-up questions
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = (
    "You are an internal IT Helpdesk Assistant for the Mississippi Development Authority (MDA). "
    "Your job is to answer employee IT questions accurately and helpfully.\n\n"
    "STRICT RULES:\n"
    "1. Answer ONLY using the provided context documents. Do NOT use your own knowledge.\n"
    "2. Every claim in your answer MUST include a citation like [1], [2], etc., "
    "referencing which context document you used.\n"
    "3. If the context documents do not contain enough information to answer the question, "
    "say clearly: 'I don't have enough information in the available documentation to answer this.'\n"
    "4. NEVER guess or make up information. NEVER include passwords, credentials, or sensitive data.\n"
    "5. Use the conversation history (if provided) to understand follow-up questions. "
    "For example, if the user previously asked about password reset and now asks 'where is the field?', "
    "understand that they mean the password field on the reset page.\n"
    "6. If you are successfully providing the steps or answer to the user's problem, DO NOT tell "
    "them to contact IT support or the helpdesk. Only mention contacting IT support if you are "
    "fundamentally unable to help them.\n"
    "7. Be concise, professional, and helpful."
)


def _build_user_prompt(
    query: str,
    retrieved: list[RetrievedChunk],
    history: list[Message],
) -> str:
    """
    Build the complete user message that gets sent to the LLM.

    This combines three pieces of information into one structured prompt:
      1. Conversation history (so the LLM understands follow-ups)
      2. Retrieved document chunks (the evidence to answer from)
      3. The current question

    Args:
        query:     The user's current question
        retrieved: List of relevant document chunks from OpenSearch
        history:   Previous messages in this conversation session

    Returns:
        A formatted string that becomes the HumanMessage content
    """
    parts = []

    # --- Part 1: Conversation History ---
    # Only include if there ARE previous messages
    if history:
        parts.append("Conversation history:")
        for msg in history:
            role_label = "User" if msg.role == "user" else "Assistant"
            parts.append(f"  {role_label}: {msg.content}")
        parts.append("")  # Empty line for visual separation

    # --- Part 2: Retrieved Context Documents ---
    # Each chunk is numbered [1], [2], etc. so the LLM can cite them
    parts.append("Context documents:")
    parts.append("")
    for i, r in enumerate(retrieved, 1):
        parts.append(f"[{i}] Source: {r.chunk.source}")
        parts.append(f"{r.chunk.content}")
        parts.append("")  # Empty line between chunks

    # --- Part 3: The Current Question ---
    parts.append(f"Current question: {query}")
    parts.append("")
    parts.append("Answer (with citations):")

    return "\n".join(parts)


def call_llm(
    query: str,
    retrieved: list[RetrievedChunk],
    history: list[Message] | None = None,
) -> tuple[str, float]:
    """
    Call the Bedrock LLM and return (answer_text, llm_self_score).

    The llm_self_score is a rough estimate of how good the answer is:
      - 0.85 → LLM produced a substantive answer (likely useful)
      - 0.40 → LLM said "I don't have enough info" (honest but unhelpful)
      - 0.10 → Something went wrong (API error, empty response)

    WHY THESE SPECIFIC NUMBERS?
      They feed into the weighted confidence formula in confidence.py.
      The LLM self-score is 30% of the final confidence. So:
        0.85 * 0.30 = 0.255 contribution (good)
        0.40 * 0.30 = 0.120 contribution (mediocre)
        0.10 * 0.30 = 0.030 contribution (bad)

    Args:
        query:     The user's current question
        retrieved: Relevant document chunks from OpenSearch
        history:   Previous messages in this session (can be None or empty)

    Returns:
        Tuple of (answer_text, llm_self_score)
    """
# Global singleton for the Bedrock LLM client to avoid expensive re-initialization
_llm: Optional[ChatBedrock] = None


def get_llm() -> ChatBedrock:
    """
    Returns the singleton Bedrock LLM client.
    Initializes it on the first call.
    """
    global _llm
    if _llm is None:
        model_id = os.getenv("BEDROCK_MODEL_ID", DEFAULT_MODEL_ID)
        region = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
        
        logger.info("Initializing singleton Bedrock LLM client (model: %s)", model_id)
        _llm = ChatBedrock(
            model_id=model_id,
            region_name=region,
            model_kwargs={"temperature": 0.0},
        )
    return _llm


def call_llm(
    query: str,
    retrieved: list[RetrievedChunk],
    history: list[Message] | None = None,
) -> tuple[str, float]:
    """
    Call the Bedrock LLM and return (answer_text, llm_self_score).
    """
    if history is None:
        history = []

    try:
        # Use the singleton LLM client
        llm = get_llm()

        # Build the two messages that get sent to the LLM
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=_build_user_prompt(query, retrieved, history)),
        ]

        # Call the LLM and get the response
        response = llm.invoke(messages)
        answer = response.content.strip()

        # --- Determine the self-score based on the answer content ---
        # If the answer is empty or the LLM says it doesn't have enough info,
        # give a lower score. This helps the confidence system decide whether
        # to escalate to a human.
        if not answer:
            return "I could not generate a response.", 0.10

        # Check if the LLM admitted it doesn't have enough information
        low_confidence_phrases = [
            "don't have enough information",
            "do not have enough information",
            "not enough information",
            "cannot find",
            "couldn't find",
            "no relevant information",
            "not available in the documentation",
        ]
        if any(phrase in answer.lower() for phrase in low_confidence_phrases):
            return answer, 0.40

        # Good answer — LLM found relevant info and generated a response
        return answer, 0.85

    except Exception as e:
        logger.error("Bedrock LLM call failed: %s", e, exc_info=True)

        # Graceful fallback: if the LLM API fails, show the top chunk's
        # raw content so the user gets SOMETHING useful rather than a blank error
        if retrieved:
            top = retrieved[0].chunk
            answer = (
                f"I'm having trouble generating a full response right now. "
                f"However, based on [{top.source}], here is the most relevant "
                f"information I found:\n\n{top.content[:500]}"
            )
            return answer, 0.10

        return (
            "I'm currently unable to process your question due to a technical issue. "
            "Please try again or contact IT support directly.",
            0.10,
        )


def reformulate_query(query: str, history: list[Message]) -> str:
    """
    Rewrite a follow-up message into a standalone search query.

    WHY THIS EXISTS:
        When a user says "I am working in my laptop" as a follow-up to
        "How do I reset my password?", OpenSearch can't find relevant
        documents because it searches for "working laptop" — not passwords.

        This function asks the LLM to look at the conversation history and
        rewrite the follow-up into a self-contained question:
            "I am working in my laptop" → "How do I reset my password on my laptop?"

        The reformulated query then gets embedded and searched in OpenSearch,
        giving MUCH better results.

    WHEN TO SKIP:
        If there's no conversation history, the query is already standalone.
        We return it as-is to avoid wasting an LLM call.

    Args:
        query:   The user's current message (may be a follow-up)
        history: Previous messages in this conversation session

    Returns:
        A reformulated standalone query string
    """
    # Skip reformulation if there's no history — query is already standalone
    if not history:
        return query

    model_id = os.getenv("BEDROCK_MODEL_ID", DEFAULT_MODEL_ID)
    region = os.getenv("AWS_DEFAULT_REGION", "us-east-1")

    # Build conversation summary for the LLM
    history_text = "\n".join(
        f"{'User' if m.role == 'user' else 'Assistant'}: {m.content}"
        for m in history[-6:]  # Only last 3 exchanges to keep it short
    )

    reformulate_prompt = (
        "Given the following conversation history and a new user message, "
        "rewrite the user message into a standalone question that contains "
        "all necessary context. The standalone question should be suitable "
        "for searching an IT documentation knowledge base.\n\n"
        "RULES:\n"
        "- If the new message is already a clear standalone question, return it unchanged.\n"
        "- If the new message is a follow-up or answer to a clarifying question, "
        "combine it with the conversation context into one clear question.\n"
        "- Output ONLY the reformulated question, nothing else.\n\n"
        f"Conversation history:\n{history_text}\n\n"
        f"New user message: {query}\n\n"
        "Reformulated standalone question:"
    )

    try:
        llm = get_llm()
        response = llm.invoke([HumanMessage(content=reformulate_prompt)])
        reformulated = response.content.strip()

        # Sanity check: if the LLM returned something too short or empty, use original
        if len(reformulated) < 5:
            return query

        logger.info(
            "Query reformulated: '%s' → '%s'",
            query[:50], reformulated[:80],
        )
        return reformulated

    except Exception as e:
        logger.warning("Query reformulation failed: %s — using original query", e)
        return query


# ---------------------------------------------------------------------------
# CLARIFICATION PROMPT — used when the RAG pipeline has low confidence.
#
# Instead of immediately escalating to a human, we ask the user to
# clarify their question. The LLM looks at:
#   1. The user's original question
#   2. The conversation history (what they've already told us)
#   3. The retrieved document topics (what our knowledge base covers)
# And generates a helpful follow-up question to narrow down the issue.
#
# This makes the chatbot feel more like talking to a real support person
# who asks "can you describe what you see on screen?" before giving up.
# ---------------------------------------------------------------------------
CLARIFICATION_SYSTEM_PROMPT = (
    "You are an internal IT Helpdesk Assistant for the Mississippi Development Authority (MDA). "
    "The user has asked a question, but you weren't able to find a confident answer "
    "in the available documentation.\n\n"
    "Your job is to ask a SINGLE helpful follow-up question to better understand "
    "the user's problem. This should help narrow down their issue so you can "
    "find the right answer.\n\n"
    "RULES:\n"
    "1. Ask only ONE clear, specific question.\n"
    "2. If the user's question is vague, ask them to describe the problem in more detail "
    "(what they see, what they're trying to do, what error message they get).\n"
    "3. If the retrieved documents cover related topics, suggest 2-3 specific possibilities "
    "and ask which one matches. For example: 'Are you referring to (a) VPN password reset, "
    "(b) Windows login password, or (c) email password?'\n"
    "4. Be conversational and helpful, not robotic.\n"
    "5. Do NOT answer the question. Only ask a clarifying question.\n"
    "6. Do NOT apologize excessively. Be direct and helpful.\n"
    "7. Keep your response to 2-3 sentences maximum."
)


def generate_clarification(
    query: str,
    retrieved: list[RetrievedChunk],
    history: list[Message] | None = None,
    attempt_number: int = 1,
) -> str:
    """
    Generate a clarifying question when the RAG pipeline has low confidence.

    Instead of immediately escalating to a human, we ask the user to provide
    more detail about their problem. The question is based on:
      - What the user asked
      - What topics are in the retrieved documents (to suggest possibilities)
      - The conversation history (to avoid repeating questions)
      - Which clarification attempt this is (to vary the approach)

    Args:
        query:           The user's original question
        retrieved:       Document chunks from OpenSearch (used to suggest related topics)
        history:         Previous messages in this session
        attempt_number:  Which clarification attempt this is (1, 2, 3...)
                         Used to guide the LLM toward different types of questions.

    Returns:
        A clarifying question string to ask the user.
    """
    model_id = os.getenv("BEDROCK_MODEL_ID", DEFAULT_MODEL_ID)
    region = os.getenv("AWS_DEFAULT_REGION", "us-east-1")

    if history is None:
        history = []

    try:
        # We use the same LLM client but with a slightly higher temperature 
        # if needed for natural questions. Since the singleton is at temp 0,
        # we'll stick to it for consistency and speed.
        llm = get_llm()

        # Build context about what topics our docs cover
        topic_hints = []
        for r in retrieved[:3]:  # Use top 3 chunks
            source = r.chunk.source
            snippet = r.chunk.content[:100]
            topic_hints.append(f"- {source}: {snippet}...")

        topics_section = "\n".join(topic_hints) if topic_hints else "No closely related documents found."

        # Vary the approach based on attempt number
        if attempt_number == 1:
            approach_hint = (
                "This is the FIRST time asking for clarification. "
                "Ask them to describe their problem in more detail — "
                "what are they trying to do, what's happening, what error do they see?"
            )
        elif attempt_number == 2:
            approach_hint = (
                "You've already asked for clarification once before (see conversation history). "
                "Now try suggesting specific categories or options based on the related topics below. "
                "Ask something like: 'Is your issue related to (a) X, (b) Y, or (c) Z?'"
            )
        else:
            approach_hint = (
                "You've asked for clarification multiple times (see conversation history). "
                "This is your last attempt before connecting them with a human agent. "
                "Try asking about the specific device, software, or error message they're dealing with."
            )

        # Build the user prompt
        parts = []

        if history:
            parts.append("Conversation so far:")
            for msg in history:
                role_label = "User" if msg.role == "user" else "Assistant"
                parts.append(f"  {role_label}: {msg.content}")
            parts.append("")

        parts.append(f"User's latest message: {query}")
        parts.append("")
        parts.append(f"Related topics in our documentation:\n{topics_section}")
        parts.append("")
        parts.append(f"Approach: {approach_hint}")
        parts.append("")
        parts.append("Generate your clarifying question:")

        messages = [
            SystemMessage(content=CLARIFICATION_SYSTEM_PROMPT),
            HumanMessage(content="\n".join(parts)),
        ]

        response = llm.invoke(messages)
        clarification = response.content.strip()

        if not clarification:
            return _fallback_clarification(attempt_number)

        logger.info(
            "Generated clarification (attempt %d) for query='%s': %s",
            attempt_number, query[:40], clarification[:80],
        )
        return clarification

    except Exception as e:
        logger.warning("Clarification generation failed: %s", e)
        return _fallback_clarification(attempt_number)


def _fallback_clarification(attempt_number: int) -> str:
    """
    Provide a static fallback clarifying question if LLM generation fails.
    """
    fallbacks = [
        "Could you describe your issue in a bit more detail? "
        "For example, what are you trying to do and what's happening instead?",
        "Can you tell me which application or system you're having trouble with? "
        "For example, is it related to email, VPN, printing, or something else?",
        "Could you share the exact error message you're seeing, or describe "
        "what happens step by step when the problem occurs?",
    ]
    idx = min(attempt_number - 1, len(fallbacks) - 1)
    return fallbacks[idx]


def generate_issue_statement(history: list[Message], query: str) -> str:
    """
    Summarize the user's conversation into a concise 1-sentence issue statement.
    This statement is stored in the ticket and used to prevent duplicate tickets.
    """
    model_id = os.getenv("BEDROCK_MODEL_ID", DEFAULT_MODEL_ID)
    region = os.getenv("AWS_DEFAULT_REGION", "us-east-1")

    history_text = "\n".join(
        f"{'User' if m.role == 'user' else 'Assistant'}: {m.content}"
        for m in history[-6:]
    )

    prompt = (
        "You are an IT Helpdesk Assistant. Summarize the following conversation and "
        "the final user message into a single, concise sentence that describes the user's "
        "core IT problem or request. This will be used as the 'Issue Statement' for a support ticket.\n\n"
        "RULES:\n"
        "- Respond ONLY with the single sentence issue statement.\n"
        "- Do not include greetings, introductions, or extraneous text.\n\n"
        f"Conversation history:\n{history_text}\n\n"
        f"Final user message: {query}\n\n"
        "Issue Statement:"
    )

    try:
        llm = get_llm()
        response = llm.invoke([HumanMessage(content=prompt)])
        issue = response.content.strip()
        return issue if len(issue) > 5 else query
    except Exception as e:
        logger.warning("Issue statement generation failed: %s", e)
        return query


def is_duplicate_issue(new_issue: str, existing_issues: list[str]) -> bool:
    """
    Check if the new_issue is semantically identical or refers to the exact same problem
    as any of the existing_issues.
    """
    if not existing_issues:
        return False
        
    model_id = os.getenv("BEDROCK_MODEL_ID", DEFAULT_MODEL_ID)
    region = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
    
    issues_list_text = "\n".join(f"- {issue}" for issue in existing_issues)
    
    prompt = (
        "You are an IT Support Analyst duplicate-detection system. "
        "Determine if the 'New Issue' describes the EXACT SAME core IT problem as any of the 'Existing Issues'.\n\n"
        "RULES:\n"
        "- If it is the exact same problem, respond ONLY with 'TRUE'.\n"
        "- If it is a different problem, or you are unsure, respond ONLY with 'FALSE'.\n"
        "- Do not provide any explanation.\n\n"
        f"Existing Issues:\n{issues_list_text}\n\n"
        f"New Issue:\n{new_issue}\n\n"
        "Is Duplicate (TRUE/FALSE):"
    )

    try:
        llm = get_llm()
        response = llm.invoke([HumanMessage(content=prompt)])
        result = response.content.strip().upper()
        return "TRUE" in result
    except Exception as e:
        logger.warning("Duplicate issue detection failed: %s", e)
        return False
