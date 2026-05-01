"""
MDA AI Helpdesk Assistant — Application Entry Point

This is where the FastAPI application is created and configured.
It handles:
  - Loading environment variables from .env
  - Setting up logging
  - Initializing the RAG pipeline at server startup
  - Mounting API routers (chat, tickets)
  - Health check endpoint

STARTUP FLOW:
    1. Load .env file (AWS credentials, OpenSearch endpoint, etc.)
    2. Configure logging
    3. Create FastAPI app with lifespan manager
    4. On startup: initialize the RAG pipeline (connect to Bedrock + OpenSearch)
    5. Mount API routers
    6. Server is ready to accept requests
"""

import os
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from dotenv import load_dotenv

# 1. Load your local secrets immediately
load_dotenv()

# 2. Setup standard structured logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


# 3. Create a 'Lifespan' manager.
# This lets us run specific infrastructure checks the second the server starts,
# before it accepts any user requests.
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Startup and shutdown lifecycle for the FastAPI app.

    On startup:
      - Check that required environment variables are set
      - Initialize the RAG pipeline (Bedrock + OpenSearch connections)

    On shutdown:
      - Log a clean shutdown message
    """
    # --- Startup phase ---
    logger.info("MDA Helpdesk API is starting up...")

    # Check required environment variables
    missing_vars = []
    for var in ["OPENSEARCH_ENDPOINT", "AWS_DEFAULT_REGION"]:
        if not os.getenv(var):
            missing_vars.append(var)

    if missing_vars:
        logger.warning(
            "WARNING: Missing environment variables: %s. "
            "The RAG pipeline will fail to initialize.",
            ", ".join(missing_vars),
        )

    # Initialize the RAG pipeline (connects to Bedrock + OpenSearch)
    from rag import pipeline

    if pipeline.initialize():
        logger.info("RAG pipeline is ready to accept queries.")
    else:
        logger.error(
            "RAG pipeline failed to initialize. "
            "The /api/v1/chat/query endpoint will return errors."
        )

    yield  # The server runs and takes requests here

    # --- Shutdown phase ---
    logger.info("MDA Helpdesk API is shutting down...")


# 4. Initialize the actual FastAPI Application
app = FastAPI(
    title="MDA AI Helpdesk Assistant API",
    description="Internal backend API for the Mississippi Development Authority helpdesk PoC.",
    version="0.2.0",
    lifespan=lifespan,
)

# 4b. Add CORS middleware
# This allows our frontend (running on a different port) to call this API.
# Without this, the browser blocks cross-origin requests for security.
# In production, replace "*" with your actual frontend domain.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],       # Allow all origins (use specific domains in production)
    allow_credentials=True,
    allow_methods=["*"],       # Allow all HTTP methods (GET, POST, etc.)
    allow_headers=["*"],       # Allow all headers
)

# 5. Include your Routers
# Each router is a group of related endpoints. We mount them at specific URL prefixes.
#   - /api/v1/chat   → handles user questions (chat.py)
#   - /api/v1/tickets → lets you view escalated tickets (tickets.py)
from api.chat import router as chat_router
from api.tickets import router as tickets_router

app.include_router(chat_router, prefix="/api/v1/chat", tags=["Chat"])
app.include_router(tickets_router, prefix="/api/v1/tickets", tags=["Tickets"])


@app.get("/")
async def root():
    """Redirects the root URL to the interactive Swagger UI docs."""
    return RedirectResponse(url="/docs")


# 6. Basic Health Check Endpoint
@app.get("/health")
def health_check():
    """A simple endpoint to verify the server is alive and functioning."""
    logger.info("Health check endpoint was pinged.")
    return {
        "status": "online",
        "project": "MDA AI Helpdesk PoC",
        "version": "0.2.0",
        "message": "The API is up and running successfully!",
    }


# 7. Allow running with `python3 main.py` directly
# The "if __name__" guard means this block ONLY runs when you execute
# the file directly (python3 main.py), NOT when it's imported by another file.
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
