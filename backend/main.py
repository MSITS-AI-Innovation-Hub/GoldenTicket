import os
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from dotenv import load_dotenv

# 1. Load your local secrets immediately
load_dotenv()

# 2. Setup standard structured logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger(__name__)

# 3. Create a 'Lifespan' manager. 
# This lets us run specific infrastructure checks the second the server starts,
# before it accepts any user requests.
@asynccontextmanager
async def lifespan(app: FastAPI):
    # --- Startup phase ---
    logger.info("MDA Helpdesk API is starting up...")
    
    # We can check if our environment is healthy right away!
    if not os.getenv("S3_BUCKET_NAME"):
        logger.warning("WARNING: S3_BUCKET_NAME is not set in .env. AWS integrations will fail.")
        
    yield # The server runs and takes requests here
    
    # --- Shutdown phase ---
    logger.info("MDA Helpdesk API is shutting down...")

# 4. Initialize the actual FastAPI Application
app = FastAPI(
    title="MDA AI Helpdesk Assistant API",
    description="Internal backend API for the Mississippi Development Authority helpdesk PoC.",
    version="0.1.0",
    lifespan=lifespan
)

# 5. Include your Routers (Commented out for now until you create them)
# Once you create backend/api/chat.py, you will uncomment these lines to attach the routes:
# from api.chat import router as chat_router
# app.include_router(chat_router, prefix="/api/v1/chat", tags=["Chatting"])

# 6. Basic Health Check Endpoint
@app.get("/health")
def health_check():
    """A simple endpoint to verify the server is alive and functioning."""
    logger.info("Health check endpoint was pinged.")
    return {
        "status": "online",
        "project": "MDA AI Helpdesk PoC",
        "message": "The API is up and running successfully!"
    }
