# MDA AI Helpdesk Assistant - Architecture & Pipeline

This document outlines the complete architectural design and step-by-step data pipeline for the MDA AI Helpdesk Proof of Concept (PoC). It covers the data ingestion process, frontend interface, the FastAPI backend, the RAG orchestration, and external AWS integrations.

---

## 1. Data Ingestion Pipeline

Before the chatbot can answer questions, raw IT documents must be processed and loaded into our vector database. This happens through an automated offline data pipeline:

```mermaid
flowchart LR
    subgraph S3 [AWS S3 Bucket]
        RawPDF["Raw PDF Documents\n(mda-helpdesk-poc-docs)"]
    end

    subgraph DataPipeline [Data Management Scripts]
        Fetch["fetchdocuments.py\n(Downloads PDFs to local)"]
        Clean["clean_docs.py\n(Cleans & Normalizes text)"]
        Chunk["create_data_chunks.py\n(Splits into smaller chunks)"]
        UpS3["uploading_chunks_to_s3.py\n(Backs up chunks to S3)"]
        Embed["making_vector_embed.py\n(Generates Embeddings)"]
    end

    subgraph VectorDB [Amazon OpenSearch Serverless]
        Index[("helpdesk-docs-index")]
    end

    RawPDF -->|boto3 download| Fetch
    Fetch --> Clean
    Clean --> Chunk
    Chunk --> UpS3
    Chunk -->|Bedrock Titan| Embed
    Embed -->|Bulk Indexing| Index
```

### Ingestion Steps:
1. **Fetching**: `fetchdocuments.py` downloads raw IT Helpdesk PDFs from the designated AWS S3 bucket.
2. **Cleaning**: `clean_docs.py` strips out formatting, headers, footers, and normalizes the text.
3. **Chunking**: `create_data_chunks.py` splits the cleaned documents into smaller, semantically meaningful text chunks.
4. **S3 Backup**: `uploading_chunks_to_s3.py` uploads the processed chunks back to S3 for backup.
5. **Embedding & Indexing**: `making_vector_embed.py` runs the chunks through the Amazon Bedrock Titan Text Embedding model to generate 1024-dimensional vectors, and pushes them into the Amazon OpenSearch Serverless index.

---

## 2. High-Level Architecture Overview

The system is composed of a lightweight frontend, a Python FastAPI backend, and an AWS-powered AI infrastructure.

```mermaid
flowchart TD
    subgraph Frontend [Browser (Frontend)]
        UI["Web Chat Interface\n(HTML/CSS/Vanilla JS)"]
    end

    subgraph Backend [FastAPI Backend Server]
        API["API Router\n(/chat/query, /chat/escalate)"]
        Orch["RAG Pipeline Orchestrator"]
        Mem[("In-Memory Session\nHistory")]
        Intent["Intent Classifier"]
        Ticketing[("In-Memory Ticket Store")]
        
        Orch --> Intent
        Orch <--> Mem
        Orch --> Ticketing
    end

    subgraph AWS [AWS Infrastructure]
        BedrockEmb["Amazon Bedrock\nTitan Text Embeddings v2"]
        OpenSearch[("Amazon OpenSearch Serverless\nVector DB")]
        BedrockLLM["Amazon Bedrock\nConverse API"]
    end

    UI <-->|REST API via CORS| API
    API <--> Orch
    
    Orch <-->|1. Reformulate Query| BedrockLLM
    Orch <-->|2. Generate Embedding| BedrockEmb
    Orch <-->|3. Vector Search| OpenSearch
    Orch <-->|4. Generate/Clarify| BedrockLLM
```

---

## 2. Core Components Breakdown

### 2.1 Frontend
- **Interface**: Built with pure HTML, CSS, and Vanilla JavaScript (`app.js`).
- **Functionality**: Manages user input, dynamically renders chat bubbles, displays system messages, and dynamically renders the ticket escalation form when requested by the backend. It maintains a `session_id` to link conversations.

### 2.2 Backend API (FastAPI)
- **`main.py`**: The application entry point. Sets up CORS, initializes connection to AWS upon startup via a lifespan context manager, and routes endpoints.
- **`chat.py`**: Exposes `/api/v1/chat/query` for processing user messages and `/api/v1/chat/escalate` for manual/automatic ticket creation.
- **`tickets.py`**: Exposes endpoints to retrieve existing tickets for admin visibility.

### 2.3 RAG Orchestrator (`rag/pipeline.py`)
This is the "brain" of the backend that orchestrates the flow of data between all internal logic modules and external AWS services.
- **`intent.py`**: Evaluates the user query to categorize it as `GREETING`, `OFF_TOPIC`, `ESCALATION`, or `IT_HELPDESK`. Bypasses the expensive RAG process for non-IT queries.
- **`memory.py`**: Manages session-based conversation history allowing the bot to retain context for follow-up questions.
- **`retriever.py`**: Connects to **Amazon Bedrock** (Titan text embeddings v2) to convert user queries to vectors and performs a K-Nearest Neighbors vector search against **Amazon OpenSearch Serverless** to find relevant knowledge base document chunks.
- **`llm.py`**: Interfaces with the AWS Bedrock Converse API to reformulate queries based on chat history, answer questions using retrieved context, and generate clarifying questions.
- **`confidence.py`**: Evaluates the LLM’s answer and the retrieved chunks to generate a confidence score. If the score falls below a set threshold (`0.70`), it triggers the escalation protocol.
- **`ticketing.py`**: A mock service mimicking an internal helpdesk platform. Prevents duplicate tickets for the same user and handles escalated issues.

---

## 3. Step-by-Step Execution Pipeline

When a user types a message in the chat interface, the system executes the following step-by-step pipeline:

```mermaid
flowchart TD
    Start(["User sends query"]) --> GetSession["Retrieve Session & History"]
    GetSession --> Intent{"Classify Intent"}

    %% Intent Branches
    Intent -->|GREETING / OFF_TOPIC| Canned["Return Canned Response"]
    Intent -->|ESCALATION| EscCheck{"Existing Ticket?"}
    Intent -->|IT_HELPDESK| RAGStart["Reformulate Query"]

    %% Escalation Branch
    EscCheck -->|Yes| EscNotice["Notify: Duplicate Ticket"]
    EscCheck -->|No| EscForm["Request Name & Email\nto Create Ticket"]

    %% RAG Branch
    RAGStart --> Embed["Generate Vector Embedding\n(Bedrock Titan)"]
    Embed --> Search["K-NN Vector Search\n(OpenSearch)"]
    Search --> LLM["Generate Answer & Self-Score\n(Bedrock Converse API)"]
    LLM --> ConfScore["Calculate Confidence Score"]
    
    ConfScore --> ConfCheck{"Confidence >= 0.70?"}
    
    %% Confidence Logic
    ConfCheck -->|Yes| FinalAnswer["Return Final Answer & Citations"]
    ConfCheck -->|No / Implies Esc.| ClarifyCheck{"Clarification\nAttempts < 3?"}

    %% Clarification Logic
    ClarifyCheck -->|Yes| ClarifyQ["Generate Clarifying Question"]
    ClarifyCheck -->|No| EscForm

    %% End Points
    Canned --> End(["End"])
    EscNotice --> End
    EscForm --> Ticket["Create Ticket & Save to DB"] --> End
    FinalAnswer --> End
    ClarifyQ --> End
```

### Step 1: Session & History Retrieval
- The frontend sends the user's `query` and `session_id` via a POST request.
- The pipeline looks up the `session_id` in `memory.py` to retrieve previous messages, ensuring context awareness.

### Step 2: Intent Classification
- The `intent.py` module evaluates the user query along with recent chat history.
- **If `GREETING` or `OFF_TOPIC`**: An immediate canned/redirect response is returned. The pipeline stops.
- **If `ESCALATION`**: Checks for existing open tickets. If none, prompts the user for name/email to create a ticket. The pipeline stops.
- **If `IT_HELPDESK`**: The pipeline proceeds to the full RAG process.

### Step 3: Query Reformulation
- Because follow-up questions (e.g., "how do I reset it?") lack context, `llm.py` uses the conversation history to rewrite the query into a standalone sentence (e.g., "How do I reset my Windows password?").

### Step 4: Embedding & Vector Retrieval
- The reformulated query is sent to **Amazon Bedrock (Titan Embeddings)** to generate a 1024-dimensional vector.
- The vector is sent to **Amazon OpenSearch Serverless** to find the top 5 most relevant document chunks from the helpdesk knowledge base.

### Step 5: Answer Generation
- The original query, conversation history, and the 5 retrieved chunks are bundled into a prompt.
- **Amazon Bedrock Converse API** generates an answer based strictly on the provided document chunks. The LLM also self-scores its answer.

### Step 6: Confidence Evaluation & Clarification Loop
- `confidence.py` calculates a final confidence score based on chunk relevance and LLM self-scoring.
- **If High Confidence (>= 0.70)**: 
  - The answer is finalized, saved to memory, and returned to the user with citations.
- **If Low Confidence (< 0.70) or Explicit Helpdesk Refusal**:
  - The pipeline checks `_clarification_counts`. 
  - **Attempt < 3**: The LLM generates a clarifying question (e.g., "Are you trying to reset your Windows or VPN password?"). No ticket is created yet.
  - **Attempt >= 3**: The clarification loop is exhausted. The system asks the user for their Name and Email to escalate the issue.

### Step 7: Ticket Escalation (if required)
- If the frontend receives `needs_user_info = true`, it displays an escalation form.
- Upon form submission, the `/api/v1/chat/escalate` endpoint is hit.
- `ticketing.py` checks for duplicate open tickets. If clear, a new ticket (e.g., `TKT-0001`) is generated, attaching the full conversation history.

---

## 4. Key Design Decisions

1. **Gatekeeping via Intent Classification**: Protects AWS resources by rejecting off-topic queries immediately without running the RAG pipeline.
2. **Clarification Loop**: Reduces false-positive tickets. The bot attempts to clarify ambiguous questions up to 3 times before giving up.
3. **Duplicate Ticket Prevention**: Prevents frustrated users from spamming the helpdesk database by enforcing a "One Open Ticket per User" rule.
4. **Contextual Query Reformulation**: Crucial for Vector DB accuracy. OpenSearch struggles with pronouns ("it", "this"), so queries are contextually rewritten prior to vectorization.
