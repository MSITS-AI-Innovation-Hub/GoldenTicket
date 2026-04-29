"""
Intent Classifier — determines what TYPE of message the user sent
BEFORE running the expensive RAG pipeline.

WHY THIS EXISTS:
    Without this, every message goes through the full RAG pipeline:
      "hello"           → searches OpenSearch → calls LLM → low confidence → junk ticket
      "did you eat?"    → searches OpenSearch → calls LLM → low confidence → junk ticket

    This wastes API calls (Bedrock + OpenSearch) and creates garbage tickets.

    With this classifier, we check the intent FIRST using a tiny LLM call (~150 tokens),
    and only route real IT questions to the expensive pipeline.

HOW IT WORKS:
    1. Send a small classification prompt to the same Bedrock Nova Lite model
    2. The LLM returns one of three categories:
       - GREETING    → "hi", "hello", "thanks" → instant friendly reply
       - OFF_TOPIC   → "did you eat?", "what's 2+2?" → polite redirect
       - IT_HELPDESK → "VPN broken", "reset password" → full RAG pipeline
    3. Only IT_HELPDESK messages proceed to vector search + LLM generation

COST:
    The classification prompt is ~150-200 tokens. The full RAG pipeline prompt
    is ~2000+ tokens. So we save ~90% of token cost on non-IT messages.
"""

import json
import logging
import os
from dataclasses import dataclass

from langchain_aws import ChatBedrock
from langchain_core.messages import HumanMessage, SystemMessage

logger = logging.getLogger(__name__)

DEFAULT_MODEL_ID = "us.amazon.nova-lite-v1:0"


# ---------------------------------------------------------------------------
# CLASSIFICATION PROMPT — tells the LLM to act as a message router.
#
# Key design decisions:
#   1. We give explicit examples for each category to reduce ambiguity
#   2. We ask for JSON output so parsing is reliable (no fuzzy string matching)
#   3. The prompt is deliberately small to minimize latency and cost
#   4. We err on the side of IT_HELPDESK — if uncertain, let the pipeline handle it
# ---------------------------------------------------------------------------
CLASSIFIER_SYSTEM_PROMPT = (
    "You are a message classifier for an IT Helpdesk chatbot at MDA "
    "(Mississippi Development Authority). Your ONLY job is to classify "
    "the user's latest message into exactly ONE category based on the "
    "conversation context.\n\n"
    "Categories:\n\n"
    "1. GREETING — Simple greetings, pleasantries, salutations, or farewell messages.\n"
    "   Examples: 'hi', 'hello', 'good morning', 'hey there', 'thanks', "
    "'thank you', 'bye', 'goodbye'\n\n"
    "2. ESCALATION — The user is explicitly asking to talk to a human, create "
    "a ticket, escalate the issue, or expressing extreme frustration/anger.\n"
    "   Examples: 'this is useless', 'create a ticket', 'I need a human', "
    "'can you create my ticket', 'talk to agent', 'helpdesk'\n\n"
    "3. OFF_TOPIC — Any question, request, or statement that is NOT related to "
    "IT support, AND is NOT a valid response to previous questions.\n"
    "   Examples: 'did you eat food?', 'what is the weather?', 'tell me a joke'\n\n"
    "4. IT_HELPDESK — Any IT support question OR a valid follow-up/response "
    "to a previous IT troubleshooting question.\n"
    "   Examples: 'reset my password', 'VPN not working', 'can't print', "
    "'b', 'yes', 'it is still broken', 'my laptop'\n\n"
    "IMPORTANT RULES:\n"
    "- If you are unsure, classify as IT_HELPDESK (let the pipeline handle it).\n"
    "- If the user provides a short answer like 'b' or 'yes' that makes sense "
    "in the context of the conversation history, classify as IT_HELPDESK.\n"
    "- Respond with ONLY a valid JSON object, nothing else.\n"
    "- Format: {\"intent\": \"GREETING\" | \"ESCALATION\" | \"OFF_TOPIC\" | \"IT_HELPDESK\"}"
)

# Predefined responses for non-IT intents — avoids an extra LLM call
GREETING_RESPONSES = [
    "Hello! 👋 How can I help you with MDA IT today? You can ask me about passwords, VPN, email, printers, and more.",
]

OFF_TOPIC_RESPONSE = (
    "I'm the MDA IT Helpdesk Assistant — I can only help with IT-related questions. "
    "Try asking me things like:\n"
    "• How do I reset my password?\n"
    "• How do I connect to the VPN?\n"
    "• My Outlook is not working\n"
    "• How do I add a printer?"
)


@dataclass
class IntentResult:
    """
    The result of intent classification.

    Attributes:
        intent:   One of "GREETING", "ESCALATION", "OFF_TOPIC", or "IT_HELPDESK"
        response: A pre-built response string for non-IT intents.
                  None for IT_HELPDESK (the pipeline will generate the response).
    """
    intent: str
    response: str | None = None


def classify_intent(query: str, history: list = None) -> IntentResult:
    """
    Classify the user's message into GREETING, ESCALATION, OFF_TOPIC, or IT_HELPDESK.

    Uses a lightweight LLM call with a small prompt. This is much cheaper
    than running the full RAG pipeline (~150 tokens vs ~2000+ tokens).
    It looks at the conversation history so it doesn't misclassify contextual
    follow-ups (like answering 'b' to a multiple-choice question).

    If the classification fails for any reason (API error, bad JSON, etc.),
    we default to IT_HELPDESK so the pipeline handles it.

    Args:
        query: The user's raw message text
        history: The conversation history (list of Message objects)

    Returns:
        An IntentResult with the classified intent and (for non-IT intents)
        a pre-built response string.
    """
    model_id = os.getenv("BEDROCK_MODEL_ID", DEFAULT_MODEL_ID)
    region = os.getenv("AWS_DEFAULT_REGION", "us-east-2")

    try:
        llm = ChatBedrock(
            model_id=model_id,
            region_name=region,
            model_kwargs={"temperature": 0.0},  # Deterministic classification
        )

        history_context = ""
        if history:
            # Build conversation summary for context
            history_text = "\n".join(
                f"{'User' if m.role == 'user' else 'Assistant'}: {m.content}"
                for m in history[-4:]  # Last 2 exchanges is enough context
            )
            history_context = f"\n\nRecent conversation context:\n{history_text}"

        messages = [
            SystemMessage(content=CLASSIFIER_SYSTEM_PROMPT),
            HumanMessage(content=f"Classify this message: \"{query}\"{history_context}"),
        ]

        response = llm.invoke(messages)
        raw_text = response.content.strip()

        # Parse the JSON response from the LLM
        intent = _parse_intent(raw_text)

        logger.info("Intent classified: query='%s...' → %s", query[:40], intent)

        # Build the response based on intent
        if intent == "GREETING":
            return IntentResult(intent="GREETING", response=GREETING_RESPONSES[0])
        elif intent == "OFF_TOPIC":
            return IntentResult(intent="OFF_TOPIC", response=OFF_TOPIC_RESPONSE)
        elif intent == "ESCALATION":
            return IntentResult(intent="ESCALATION", response=None)
        else:
            # IT_HELPDESK — no pre-built response, the pipeline will generate one
            return IntentResult(intent="IT_HELPDESK", response=None)

    except Exception as e:
        # If classification fails, default to IT_HELPDESK
        # It's better to run the pipeline unnecessarily than to
        # incorrectly dismiss a real IT question
        logger.warning(
            "Intent classification failed (defaulting to IT_HELPDESK): %s", e
        )
        return IntentResult(intent="IT_HELPDESK", response=None)


def _parse_intent(raw_text: str) -> str:
    """
    Extract the intent string from the LLM's JSON response.

    Handles various edge cases:
      - Clean JSON: {"intent": "GREETING"}
      - JSON wrapped in markdown: ```json\n{"intent": "GREETING"}\n```
      - Plain text fallback: if JSON parsing fails, look for keywords

    Args:
        raw_text: The raw text returned by the LLM

    Returns:
        One of "GREETING", "OFF_TOPIC", or "IT_HELPDESK"
    """
    # Try to parse as JSON first (the happy path)
    try:
        # Strip markdown code fences if present
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            # Remove ```json and ``` markers
            lines = cleaned.split("\n")
            cleaned = "\n".join(
                line for line in lines
                if not line.strip().startswith("```")
            )

        data = json.loads(cleaned)
        intent = data.get("intent", "").upper().strip()

        if intent in ("GREETING", "ESCALATION", "OFF_TOPIC", "IT_HELPDESK"):
            return intent
    except (json.JSONDecodeError, AttributeError):
        pass

    # Fallback: look for intent keywords in the raw text
    upper_text = raw_text.upper()
    if "ESCALATION" in upper_text:
        return "ESCALATION"
    elif "OFF_TOPIC" in upper_text:
        return "OFF_TOPIC"
    elif "GREETING" in upper_text:
        return "GREETING"

    # Default: let the pipeline handle it
    return "IT_HELPDESK"
