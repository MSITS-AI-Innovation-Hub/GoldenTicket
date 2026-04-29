"""
Conversation Memory — stores chat history per session so the LLM can
understand follow-up questions.

WHY THIS EXISTS:
    Without memory, every message is treated independently. If a user says
    "I want to reset my password" then follows up with "where is the field?",
    the system has NO idea "the field" refers to the password reset page.

    This module stores previous messages keyed by session_id, so we can
    include them in the LLM prompt and give it full conversation context.

STORAGE:
    For this PoC, we use a simple in-memory Python dictionary.
    - Pro: Zero setup, no database needed
    - Con: All history is lost when you restart the server
    For production, you'd swap this with DynamoDB or Redis.

HOW SESSION IDs WORK:
    - Each chat conversation gets a unique session_id (a UUID)
    - The frontend generates it when a user opens a new chat window
    - If no session_id is provided, the backend generates one
    - Two anonymous users get different session_ids, so their
      conversations stay completely separate
"""

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# How many past message pairs (user + assistant) to keep per session.
# Each pair is one question + one answer. 10 pairs = 20 messages.
#
# WHY LIMIT IT?
#   LLMs have a maximum "context window" (how much text they can read at once).
#   If we send 100 old messages, we'll exceed the limit and the API call fails.
#   10 pairs is a good balance: enough context for follow-ups, but not too much.
# ---------------------------------------------------------------------------
MAX_HISTORY_PAIRS = 10


@dataclass
class Message:
    """
    A single message in a conversation.

    Attributes:
        role:       Who sent this message — "user" or "assistant"
        content:    The actual text of the message
        timestamp:  When this message was created (for debugging/display)
    """
    role: str        # "user" or "assistant"
    content: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ConversationMemory:
    """
    Manages conversation histories for all active sessions.

    Internally, it's just a dictionary:
        {
            "session-id-aaa": [Message(...), Message(...), ...],
            "session-id-bbb": [Message(...), Message(...), ...],
        }
    """

    def __init__(self):
        """Initialize with an empty store. No sessions exist yet."""
        self._store: dict[str, list[Message]] = {}

    def get_or_create_session(self, session_id: str | None = None) -> str:
        """
        Returns a valid session_id. Creates a new session if needed.

        If the caller provides a session_id:
          - If it exists in our store, we return it (existing session)
          - If it doesn't exist, we create a new empty session with that ID

        If the caller provides None:
          - We generate a brand new UUID and create an empty session

        Args:
            session_id: Optional session ID from the frontend

        Returns:
            A valid session_id (either the one provided or a newly generated one)
        """
        if session_id is None:
            session_id = str(uuid.uuid4())
            logger.info("No session_id provided — generated new session: %s", session_id)

        if session_id not in self._store:
            self._store[session_id] = []
            logger.info("Created new conversation session: %s", session_id)

        return session_id

    def get_history(self, session_id: str) -> list[Message]:
        """
        Return the conversation history for a session.

        Returns an empty list if the session doesn't exist (safe default).
        """
        return self._store.get(session_id, [])

    def add_user_message(self, session_id: str, content: str) -> None:
        """
        Record a user's message in the session history.

        Called BEFORE we generate a response, so the LLM can see
        the current question in context with previous messages.
        """
        if session_id not in self._store:
            self._store[session_id] = []

        self._store[session_id].append(Message(role="user", content=content))
        self._trim(session_id)

    def add_assistant_message(self, session_id: str, content: str) -> None:
        """
        Record the assistant's response in the session history.

        Called AFTER the LLM generates a response, so future questions
        in this session can reference this answer.
        """
        if session_id not in self._store:
            self._store[session_id] = []

        self._store[session_id].append(Message(role="assistant", content=content))
        self._trim(session_id)

    def _trim(self, session_id: str) -> None:
        """
        Keep only the last MAX_HISTORY_PAIRS pairs of messages.

        Each pair is (user message, assistant message) = 2 messages.
        So MAX_HISTORY_PAIRS=10 means we keep the last 20 messages.

        WHY:
          - Prevents memory from growing forever
          - Keeps the LLM prompt within token limits
          - Old messages are usually less relevant anyway
        """
        max_messages = MAX_HISTORY_PAIRS * 2
        history = self._store[session_id]
        if len(history) > max_messages:
            # Slice off the oldest messages, keeping only the newest ones
            self._store[session_id] = history[-max_messages:]
            logger.debug(
                "Trimmed session %s history to %d messages",
                session_id, max_messages,
            )

    def clear_session(self, session_id: str) -> None:
        """
        Delete all history for a session.
        Useful if the user clicks "New Chat" or "Clear History".
        """
        if session_id in self._store:
            del self._store[session_id]
            logger.info("Cleared session: %s", session_id)

    @property
    def active_sessions_count(self) -> int:
        """How many active sessions exist. Useful for monitoring/debugging."""
        return len(self._store)
