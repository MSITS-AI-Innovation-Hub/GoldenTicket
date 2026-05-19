# Data Notes

## Standard Data Notice

This repository does not include real agency data. Any included datasets are placeholder samples or illustrative only.

## Data Sources Used During the PoC

| Dataset | Format | Source / Owner | Data Type | Notes |
|---|---|---|---|---|
| MDA IT Helpdesk Documents | `.docx` | Mississippi Development Authority (MDA) | Agency-provided | Internal IT documentation covering topics like password resets, VPN setup, printer configuration, docking station firmware, and ScanSnap troubleshooting |

## Data Pipeline

Raw documents were processed through the following pipeline before being used by the AI system:

1. **Fetch** — Documents downloaded from an AWS S3 bucket (`fetchdocuments.py`)
2. **Clean** — Text normalized, smart quotes replaced, non-ASCII characters removed (`clean_docs.py`)
3. **Chunk** — Documents split into smaller semantic chunks for embedding (`create_data_chunks.py`)
4. **Embed** — Chunks converted to 1024-dimensional vectors using Amazon Bedrock Titan Text Embeddings v2 (`making_vector_embed.py`)
5. **Index** — Vectors indexed into Amazon OpenSearch Serverless for k-NN similarity search

## Data Not Included

- Raw `.docx` source documents are **not included** in this repository for confidentiality reasons.
- The OpenSearch Serverless index is hosted on AWS and is not portable within this repository.
- No personally identifiable information (PII) is stored or processed by the system.

## Data Quality Notes

- Source documents varied in formatting quality; the cleaning pipeline handles smart quotes, non-ASCII characters, and null text fields.
- The knowledge base is relatively small (~10–15 documents). Retrieval accuracy and confidence scoring may behave differently with a larger corpus.
