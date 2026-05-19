# Setup & Deployment Guide

## Prerequisites

- **Python 3.11+**
- **pip** (Python package manager)
- **AWS Account** with access to:
  - Amazon Bedrock (Titan Text Embeddings v2, Nova Lite via Converse API)
  - Amazon OpenSearch Serverless (vector search collection)
  - Amazon S3 (document storage)
- **AWS CLI credentials** configured (temporary or permanent)

## Installation

### 1. Clone the Repository

```bash
git clone https://github.com/<org>/mda-ai-helpdesk-poc.git
cd mda-ai-helpdesk-poc
```

### 2. Create a Virtual Environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

Copy the example environment file and fill in your credentials:

```bash
cp .env.example .env
```

Edit `.env` with your actual values:

| Variable | Description |
|---|---|
| `AWS_ACCESS_KEY_ID` | Your AWS access key |
| `AWS_SECRET_ACCESS_KEY` | Your AWS secret key |
| `AWS_SESSION_TOKEN` | Required if using temporary credentials (keys starting with `ASIA`) |
| `AWS_DEFAULT_REGION` | AWS region (e.g., `us-east-2`) |
| `S3_BUCKET_NAME` | S3 bucket containing raw IT helpdesk documents |
| `OPENSEARCH_ENDPOINT` | OpenSearch Serverless endpoint (**without** `https://`) |

> **Important:** The `OPENSEARCH_ENDPOINT` must be the domain name only (e.g., `abc123.us-east-2.aoss.amazonaws.com`). Including `https://` will cause connection failures.

## Running the Application

### Backend (FastAPI)

```bash
cd backend
python3 main.py
```

The API server starts at `http://localhost:8000`. Interactive API docs are available at `http://localhost:8000/docs`.

### Frontend (Static File Server)

In a separate terminal:

```bash
cd frontend
python3 -m http.server 8080
```

Open your browser to `http://localhost:8080` to use the chat interface.

## Docker Deployment

To build and run using Docker:

```bash
docker build -t mda-helpdesk .
docker run --env-file .env -p 8000:8000 mda-helpdesk
```

> **Note:** The Docker image packages the backend only. The frontend can be served separately or via a reverse proxy.

## Known Setup Notes

- If you encounter `Address already in use` on port 8000, kill any lingering Python processes: `lsof -ti:8000 | xargs kill -9`
- If AWS credentials expire (`UnrecognizedClientException`), refresh your temporary credentials in `.env` and restart the server.
- The RAG pipeline initializes on server startup. If OpenSearch or Bedrock is unreachable, the server will start but the `/api/v1/chat/query` endpoint will return errors.
