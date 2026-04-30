import os
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import RedirectResponse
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
async def health_check():
    """A simple endpoint to verify the server is alive and functioning."""
    logger.info("Health check endpoint was pinged.")
    return {
        "status": "online",
        "project": "MDA AI Helpdesk PoC",
        "message": "The API is up and running successfully!"
    }

# 7. Allow running with `python3 main.py` directly
# The "if __name__" guard means this block ONLY runs when you execute
# the file directly (python3 main.py), NOT when it's imported by another file.
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
