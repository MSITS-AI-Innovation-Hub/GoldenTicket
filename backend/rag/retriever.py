"""
Retriever — loads Sujjal's pre-processed chunks from S3 and builds a FAISS
vector index using Amazon Bedrock Titan embeddings for semantic search.
"""

import json
import logging
import os
from dataclasses import dataclass, field

import boto3
import faiss
import numpy as np
from langchain_aws import BedrockEmbeddings

logger = logging.getLogger(__name__)

EMBEDDING_MODEL_ID = "amazon.titan-embed-text-v1"
EMBEDDING_DIM = 1536
INGESTION_PREFIX = "ingestion/"


@dataclass
class Chunk:
    """A single document chunk ready for retrieval."""
    chunk_id: str
    source: str
    content: str
    metadata: dict = field(default_factory=dict)
    faiss_index: int = -1


@dataclass
class RetrievedChunk:
    """A chunk returned by FAISS with its similarity score."""
    chunk: Chunk
    similarity_score: float


class Retriever:
    """Loads chunks from S3, embeds them with Bedrock Titan, and serves semantic search."""

    def __init__(self):
        self._embedder = BedrockEmbeddings(
            model_id=EMBEDDING_MODEL_ID,
            region_name=os.getenv("AWS_DEFAULT_REGION", "us-east-1"),
        )
        self._index = faiss.IndexFlatIP(EMBEDDING_DIM)
        self._chunks: list[Chunk] = []

    def load_from_s3(self, bucket: str, prefix: str = INGESTION_PREFIX) -> int:
        """Download all JSON chunk files from S3 and build the FAISS index."""
        s3 = boto3.client("s3", region_name=os.getenv("AWS_DEFAULT_REGION", "us-east-1"))
        response = s3.list_objects_v2(Bucket=bucket, Prefix=prefix)

        raw_chunks: list[Chunk] = []
        for obj in response.get("Contents", []):
            key = obj["Key"]
            if not key.endswith(".json"):
                continue
            body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
            payload = json.loads(body)
            raw_chunks.append(Chunk(
                chunk_id=key,
                source=payload.get("metadata", {}).get("source", key),
                content=payload["content"],
                metadata=payload.get("metadata", {}),
            ))

        if not raw_chunks:
            logger.warning("No chunks found in S3 at s3://%s/%s", bucket, prefix)
            return 0

        logger.info("Embedding %d chunks with Bedrock Titan...", len(raw_chunks))
        texts = [c.content for c in raw_chunks]
        embeddings = np.array(self._embedder.embed_documents(texts), dtype="float32")

        # Normalize for cosine similarity via IndexFlatIP
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        embeddings = embeddings / np.maximum(norms, 1e-10)

        self._index.add(embeddings)
        for i, chunk in enumerate(raw_chunks):
            chunk.faiss_index = i
        self._chunks = raw_chunks

        logger.info("FAISS index built — %d vectors", self._index.ntotal)
        return len(self._chunks)

    def search(self, query: str, top_k: int = 5) -> list[RetrievedChunk]:
        """Return the top-k most relevant chunks for a query."""
        query_vec = np.array(
            [self._embedder.embed_query(query)], dtype="float32"
        )
        norm = np.linalg.norm(query_vec)
        query_vec = query_vec / max(norm, 1e-10)

        scores, indices = self._index.search(query_vec, top_k)
        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx == -1:
                continue
            results.append(RetrievedChunk(
                chunk=self._chunks[idx],
                similarity_score=float(score),
            ))
        return results
