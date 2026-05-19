# MDA AI Helpdesk Assistant

## Overview

This repository contains the code and documentation for a Mississippi Artificial Intelligence Innovation Hub Proof of Concept focused on automating Tier-1 IT support. The PoC was developed to explore whether a Retrieval-Augmented Generation (RAG) pipeline could help the Mississippi Development Authority (MDA) resolve routine IT helpdesk queries autonomously, reducing the workload on human IT staff. The project demonstrates feasibility within a limited prototype environment and is not a production-ready solution.

## Agency Problem

MDA's internal IT helpdesk handles hundreds of repetitive Tier-1 requests weekly — password resets, VPN setup, printer configuration, and similar issues. This creates bottlenecks, delays critical support, and wastes skilled IT resources on routine tasks that could be answered by referencing existing documentation. An AI-enabled approach was explored to automate these routine responses while preserving the ability to escalate complex issues to human agents.

## PoC Scope and Demonstrated Capabilities

The PoC demonstrates the following capabilities:

- **Intent Classification** — Automatically categorizes user messages as Greeting, Off-Topic, Escalation, or IT Helpdesk to prevent wasted compute on non-IT queries.
- **RAG-Based Document Retrieval** — Uses Amazon OpenSearch Serverless to perform vector similarity searches (k-NN) across MDA's internal IT documentation.
- **Grounded AI Responses** — AWS Bedrock generates step-by-step answers strictly from retrieved documents, with source citations.
- **Confidence Scoring** — A mathematical scoring algorithm evaluates answer quality. Responses below a 70% threshold trigger automatic escalation.
- **Graceful Escalation** — Low-confidence cases prompt the user for contact information and auto-create a support ticket with full chat context.
- **Session Memory** — Conversation history enables contextual follow-up questions within a session.
- **Clarification Loop** — The system asks up to 3 clarifying questions before escalating to a human agent.

## Architecture Overview

The system is composed of a lightweight frontend, a Python FastAPI backend, and AWS-powered AI infrastructure. For the full architecture breakdown with diagrams, see [docs/architecture.md](docs/architecture.md).

```
User (Browser) → FastAPI Backend → Intent Classifier
                                  ↓
                          RAG Pipeline:
                            1. Query Reformulation (Bedrock LLM)
                            2. Vector Embedding (Bedrock Titan)
                            3. k-NN Search (OpenSearch Serverless)
                            4. Answer Generation (Bedrock Converse API)
                            5. Confidence Scoring
                                  ↓
                    High Confidence → Return answer + citations
                    Low Confidence  → Escalation form → Create ticket
```

## Repository Structure

```
mda-ai-helpdesk-poc/
├── README.md                          # This file
├── LICENSE                            # MIT License
├── .env.example                       # Sample environment configuration
├── .gitignore
├── Dockerfile                         # Production-ready container build
├── .dockerignore
├── requirements.txt                   # Python dependencies
├── docs/
│   ├── architecture.md                # Full architecture & pipeline documentation
│   ├── setup.md                       # Installation & deployment guide
│   ├── testing.md                     # Testing & evaluation summary
│   ├── data-notes.md                  # Data sources & governance notes
│   ├── limitations.md                 # Known limitations & disclaimer
│   └── images/                        # Architecture diagrams & screenshots
├── backend/
│   ├── main.py                        # FastAPI entry point, lifespan manager
│   ├── api/
│   │   ├── chat.py                    # POST /api/v1/chat/query and /escalate
│   │   ├── tickets.py                 # GET /api/v1/tickets
│   │   └── schemas.py                 # Pydantic request/response models
│   ├── core/
│   │   └── config.py                  # Environment variables & logging config
│   ├── rag/
│   │   ├── pipeline.py                # RAG orchestration
│   │   ├── retriever.py               # OpenSearch vector retrieval
│   │   ├── llm.py                     # Bedrock LLM integration
│   │   ├── confidence.py              # Confidence scoring algorithm
│   │   ├── intent.py                  # Intent classification
│   │   └── memory.py                  # Session-based conversation memory
│   ├── services/
│   │   └── ticketing.py               # Mock ticketing service
│   └── data_manage/
│       ├── fetchdocuments.py          # Download documents from S3
│       ├── clean_docs.py              # Clean & normalize text
│       ├── create_data_chunks.py      # Chunk documents for embedding
│       ├── making_vector_embed.py     # Generate vector embeddings
│       └── uploading_chunks_to_s3.py  # Upload chunks to S3
└── frontend/
    ├── index.html                     # Chat UI structure
    ├── style.css                      # Glassmorphism styling
    └── app.js                         # Frontend logic & API calls
```

## Setup

See [docs/setup.md](docs/setup.md) for complete installation and deployment instructions.

### Quick Start

```bash
# Clone and install
git clone https://github.com/<org>/mda-ai-helpdesk-poc.git
cd mda-ai-helpdesk-poc
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Configure
cp .env.example .env
# Edit .env with your AWS credentials

# Run backend
cd backend && python3 main.py

# Run frontend (separate terminal)
cd frontend && python3 -m http.server 8080
```

## Configuration

All configuration is handled through environment variables in `.env`. See [.env.example](.env.example) for required variables and their descriptions.

Key configuration:
- **AWS credentials** (Access Key, Secret Key, Session Token, Region)
- **S3 bucket** name for document storage
- **OpenSearch endpoint** for the vector database

## Data Notes

This repository does not include real agency data. Any included datasets are placeholder samples or illustrative only. See [docs/data-notes.md](docs/data-notes.md) for details on data sources, the ingestion pipeline, and governance notes.

## Usage

### API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/health` | Server health check |
| `POST` | `/api/v1/chat/query` | Submit a question to the helpdesk |
| `POST` | `/api/v1/chat/escalate` | Submit user info to create a support ticket |
| `GET` | `/api/v1/tickets/` | List all escalated tickets |
| `GET` | `/api/v1/tickets/{ticket_id}` | Look up a specific ticket |

### Sample Query

```bash
curl -X POST http://localhost:8000/api/v1/chat/query \
  -H "Content-Type: application/json" \
  -d '{"query": "How do I connect to the VPN?", "session_id": "test-session-001"}'
```

## Testing and Evaluation

Validation was performed through manual query testing and live demonstration at the MS AI Innovation Hub Showcase (May 5, 2026). See [docs/testing.md](docs/testing.md) for the full testing summary.

## Limitations

This PoC was developed within a limited timeline and controlled environment. Key limitations include an in-memory ticket store, no user authentication, a small knowledge base, and no automated test suite. See [docs/limitations.md](docs/limitations.md) for the complete list.

## Disclaimer

This repository contains code and supporting materials developed as part of a Mississippi Artificial Intelligence Innovation Hub Proof of Concept project. The contents are provided for prototype demonstration purposes. They are not production ready by default and may include simplified workflows, incomplete security guardrails, placeholder integrations, or reduced controls appropriate only for a Proof-of-Concept environment.

## License

MIT — see [LICENSE](LICENSE) for details.

## Contributors

- **M M Nishat** — AI & System Intelligence Lead (RAG design, prompt engineering, confidence scoring)
- **Dikshant Aryal** — Backend & Infrastructure Lead (API architecture, ticketing, logging, deployment)
- **Sujjal Chapagain** — Data & Knowledge Engineering Lead (document ingestion, embeddings, evaluation)
