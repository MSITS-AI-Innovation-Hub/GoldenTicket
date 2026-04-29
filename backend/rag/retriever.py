"""
Retriever — embeds the user's question with Amazon Bedrock Titan v2 and
performs a k-NN (k-Nearest Neighbors) vector search against the OpenSearch
Serverless index that the data team has already populated.

ARCHITECTURE NOTE:
    The data team's script (data_manage/making_vector_embed.py) has ALREADY:
      1. Read document chunks from S3
      2. Embedded each chunk with Titan Embed Text v2 (1024 dimensions)
      3. Stored the vector + text + source into OpenSearch index 'helpdesk-docs-index'

    This file does NOT touch S3 at all. It only:
      1. Embeds the user's QUESTION into a vector (same model, same dimensions)
      2. Asks OpenSearch: "find me the 5 closest document vectors to this question vector"
      3. Returns those document chunks so the LLM can use them to answer
"""

import json
import logging
import os
from dataclasses import dataclass, field

import boto3
import numpy as np
from opensearchpy import OpenSearch, RequestsHttpConnection, AWSV4SignerAuth

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# IMPORTANT: These must EXACTLY match what the data team used for indexing.
# If you embed queries with a different model or different dimensions than
# what was used to embed the documents, the search results will be garbage
# because the vectors live in different mathematical spaces.
# ---------------------------------------------------------------------------
EMBEDDING_MODEL_ID = "amazon.titan-embed-text-v2:0"   # Must match data team
EMBEDDING_DIM = 1024                                    # Must match data team
INDEX_NAME = "helpdesk-docs-index"                      # Must match data team
TOP_K_DEFAULT = 5


@dataclass
class Chunk:
    """
    Represents a single document chunk retrieved from OpenSearch.

    Fields:
        source:       Where this chunk came from (e.g., 'VPN_Setup_Guide.pdf')
        content:      The actual text of the chunk
        doc_id:       The OpenSearch document ID (useful for debugging)
        start_index:  The character position in the original document where this chunk starts
    """
    source: str
    content: str
    doc_id: str = ""
    start_index: int = 0


@dataclass
class RetrievedChunk:
    """
    A Chunk paired with its similarity score from OpenSearch.

    The score tells us HOW similar this chunk's vector is to the question's vector.
    Higher score = more relevant to the question.
    """
    chunk: Chunk
    similarity_score: float


class Retriever:
    """
    Handles two things:
      1. Embedding the user's question into a vector (via Bedrock Titan v2)
      2. Searching OpenSearch for the most similar document vectors (k-NN search)
    """

    def __init__(self):
        """
        Initialize connections to Bedrock (for embedding) and OpenSearch (for search).

        We set up these clients once when the server starts, not on every request,
        because creating clients is expensive (network handshakes, auth, etc.).
        """
        self._region = os.getenv("AWS_DEFAULT_REGION", "us-east-1")

        # Bedrock client — used to call the Titan embedding model
        self._bedrock_client = boto3.client(
            "bedrock-runtime",
            region_name=self._region,
        )

        # OpenSearch client — used to search the vector index
        # We use AWS Signature V4 auth because OpenSearch Serverless
        # requires IAM-based authentication (not username/password)
        opensearch_host = os.getenv("OPENSEARCH_ENDPOINT")
        if not opensearch_host:
            raise ValueError(
                "OPENSEARCH_ENDPOINT is not set in .env. "
                "This is required to connect to the vector search index."
            )

        credentials = boto3.Session().get_credentials()
        auth = AWSV4SignerAuth(credentials, self._region, "aoss")

        self._os_client = OpenSearch(
            hosts=[{"host": opensearch_host, "port": 443}],
            http_auth=auth,
            use_ssl=True,
            verify_certs=True,
            connection_class=RequestsHttpConnection,
            pool_maxsize=20,
        )

        logger.info(
            "Retriever initialized — Bedrock model: %s, OpenSearch index: %s",
            EMBEDDING_MODEL_ID, INDEX_NAME,
        )

    def _embed_query(self, text: str) -> list[float]:
        """
        Convert a text string into a 1024-dimensional vector using Bedrock Titan v2.

        This is the same model and settings the data team used to embed documents.
        The 'normalize: True' flag makes the vector unit-length, which is required
        for cosine similarity search to work correctly in OpenSearch.
        """
        request_body = json.dumps({
            "inputText": text,
            "dimensions": EMBEDDING_DIM,
            "normalize": True,
        })

        response = self._bedrock_client.invoke_model(
            body=request_body,
            modelId=EMBEDDING_MODEL_ID,
            accept="application/json",
            contentType="application/json",
        )

        response_body = json.loads(response["body"].read())
        vector = response_body.get("embedding")

        if not vector:
            raise RuntimeError("Bedrock returned empty embedding for query.")

        return vector

    def search(self, query: str, top_k: int = TOP_K_DEFAULT) -> list[RetrievedChunk]:
        """
        The main method: embed the question, search OpenSearch, return results.

        Steps:
          1. Convert the user's question text into a vector
          2. Send that vector to OpenSearch's k-NN endpoint
          3. OpenSearch finds the 'top_k' document vectors closest to our query vector
          4. We parse the results and return them as RetrievedChunk objects

        Args:
            query:  The user's question in plain text
            top_k:  How many results to return (default 5)

        Returns:
            A list of RetrievedChunk objects, sorted by relevance (most relevant first)
        """
        # Step 1: Embed the question
        query_vector = self._embed_query(query)
        logger.info("Query embedded successfully (%d dimensions)", len(query_vector))

        # Step 2: Build the OpenSearch k-NN query
        # This tells OpenSearch: "find me the 'k' documents whose
        # 'embedding_vector' field is closest to this query_vector"
        search_body = {
            "size": top_k,
            "query": {
                "knn": {
                    "embedding_vector": {
                        "vector": query_vector,
                        "k": top_k,
                    }
                }
            },
            # We only need these fields back — no need to return the huge embedding vector
            "_source": ["text_content", "source", "start_index"],
        }

        # Step 3: Execute the search
        response = self._os_client.search(
            index=INDEX_NAME,
            body=search_body,
        )

        # Step 4: Parse results into our RetrievedChunk objects
        results: list[RetrievedChunk] = []
        for hit in response["hits"]["hits"]:
            source_data = hit["_source"]
            results.append(RetrievedChunk(
                chunk=Chunk(
                    source=source_data.get("source", "unknown"),
                    content=source_data.get("text_content", ""),
                    doc_id=hit["_id"],
                    start_index=source_data.get("start_index", 0),
                ),
                similarity_score=float(hit["_score"]),
            ))

        logger.info(
            "OpenSearch returned %d results for query: '%s...'",
            len(results), query[:50],
        )
        return results
