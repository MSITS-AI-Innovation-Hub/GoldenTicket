"""
LLM — calls Amazon Bedrock (Nova Lite by default) with a citation-enforcing
system prompt and returns the answer text plus a self-reported confidence score.
"""

import logging
import os

from langchain_aws import ChatBedrock
from langchain_core.messages import HumanMessage, SystemMessage

from .retriever import RetrievedChunk

logger = logging.getLogger(__name__)

DEFAULT_MODEL_ID = "amazon.nova-lite-v1:0"

SYSTEM_PROMPT = (
    "You are an internal IT Helpdesk Assistant for the Mississippi Development Authority. "
    "Answer ONLY using the provided context documents. "
    "Every claim in your answer MUST include a citation like [1], [2], etc. "
    "If the context does not contain enough information to answer, say so clearly — do NOT guess. "
    "Never include credentials, passwords, or sensitive internal data in your response."
)


def _build_user_prompt(query: str, retrieved: list[RetrievedChunk]) -> str:
    blocks = []
    for i, r in enumerate(retrieved, 1):
        blocks.append(f"[{i}] Source: {r.chunk.source}\n{r.chunk.content}")
    context = "\n\n".join(blocks)
    return (
        f"Context documents:\n\n{context}\n\n"
        f"Question: {query}\n\n"
        "Answer (with citations):"
    )


def call_llm(query: str, retrieved: list[RetrievedChunk]) -> tuple[str, float]:
    """
    Call Bedrock LLM and return (answer_text, llm_self_score).
    llm_self_score is 0.85 on success, 0.10 on empty/error.
    """
    model_id = os.getenv("BEDROCK_MODEL_ID", DEFAULT_MODEL_ID)
    region = os.getenv("AWS_DEFAULT_REGION", "us-east-1")

    try:
        llm = ChatBedrock(
            model_id=model_id,
            region_name=region,
            model_kwargs={"temperature": 0.0},
        )
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=_build_user_prompt(query, retrieved)),
        ]
        response = llm.invoke(messages)
        answer = response.content.strip()

        if not answer or "do not have" in answer.lower() or "not enough" in answer.lower():
            return answer, 0.40

        return answer, 0.85

    except Exception as e:
        logger.error("Bedrock LLM call failed: %s", e)
        # Graceful fallback: excerpt from top chunk
        if retrieved:
            top = retrieved[0].chunk
            answer = f"Based on [{top.source}]: {top.content[:300]}..."
            return answer, 0.10
        return "I could not find relevant information in the documentation.", 0.10
