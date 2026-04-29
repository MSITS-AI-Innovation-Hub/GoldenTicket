# MDA AI Helpdesk Assistant — Proof of Concept

An internal IT helpdesk assistant for the Mississippi Development Authority (MDA), built as part of the AI Innovation Hub program. The system uses a Retrieval-Augmented Generation (RAG) pipeline to answer IT questions using only approved internal documentation, with automatic escalation to a ticketing system when the AI's confidence is low.

## Project Structure

```
backend/
├── main.py                        # FastAPI app entry point, lifespan manager, router mounting
├── api/
│   ├── chat.py                    # POST /api/v1/chat/query — main chat endpoint
│   ├── tickets.py                 # GET /api/v1/tickets — view escalated tickets
│   └── schemas.py                 # Pydantic request/response models
├── core/
│   └── config.py                  # Environment variable loading and logging config
├── services/
│   └── ticketing.py               # Mock ticketing service (in-memory ticket store)
├── rag/
│   ├── pipeline.py                # RAG orchestration
│   ├── retriever.py               # Document retrieval from vector store
│   ├── llm.py                     # LLM integration
│   └── confidence.py              # Confidence scoring
└── data_manage/
    ├── fetchdocuments.py           # Pull documents from S3
    ├── clean_docs.py               # Clean and normalize raw documents
    ├── create_data_chunks.py       # Chunk documents for embedding
    ├── making_vector_embed.py      # Generate vector embeddings
    └── uploading_chunks_to_s3.py   # Upload processed chunks to S3
```

## How It Works

1. A user submits a question through the `/api/v1/chat/query` endpoint
2. The system runs the question through a RAG pipeline utilizing Amazon Bedrock and OpenSearch Serverless
3. If the confidence score meets the threshold (≥ 0.70), the answer is returned with source citations
4. If confidence is below threshold, the query is automatically escalated — a support ticket is created and the user is notified

Escalated tickets can be viewed at `/api/v1/tickets/`.

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/health` | Server health check |
| `POST` | `/api/v1/chat/query` | Submit a question to the helpdesk |
| `GET` | `/api/v1/tickets/` | List all escalated tickets |
| `GET` | `/api/v1/tickets/{ticket_id}` | Look up a specific ticket |

## Setup

### Prerequisites
- Python 3.11+
- AWS credentials (for S3 document storage)

### Installation

```bash
git clone https://github.com/dikshant-aryal/mda-ai-helpdesk-poc.git
cd mda-ai-helpdesk-poc

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Environment Variables

Create a `.env` file in the project root:

```
AWS_ACCESS_KEY_ID=your_key
AWS_SECRET_ACCESS_KEY=your_secret
AWS_DEFAULT_REGION=us-east-1
S3_BUCKET_NAME=mda-helpdesk-poc-docs
```

### Running the Server

```bash
cd backend
python3 main.py
```

Or with uvicorn directly:

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

The API docs are available at `http://localhost:8000/docs` once the server is running.

### Testing

```bash
# Health check
curl http://localhost:8000/health

# Ask a question
curl -X POST http://localhost:8000/api/v1/chat/query \
  -H "Content-Type: application/json" \
  -d '{"query": "How do I connect to the VPN?", "user_id": "test.user"}'

# View escalated tickets
curl http://localhost:8000/api/v1/tickets/
```

## Tech Stack

- **FastAPI** — API framework
- **Pydantic** — Request/response validation
- **Uvicorn** — ASGI server
- **boto3** — AWS S3 integration
- **Amazon Bedrock** — Foundational models for Text Embeddings (Titan v2) and LLM (Converse API)
- **Amazon OpenSearch Serverless** — Vector database for document embeddings

## Team

- **M M Nishat** — AI & System Intelligence Lead (RAG design, prompt engineering, confidence scoring)
- **Dikshant Aryal** — Backend & Infrastructure Lead (API architecture, ticketing, logging, deployment)
- **Sujjal Chapagain** — Data & Knowledge Engineering Lead (document ingestion, embeddings, evaluation)

## License

MIT — see [LICENSE](LICENSE) for details.
