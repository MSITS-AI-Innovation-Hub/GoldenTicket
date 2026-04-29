import logging
from dotenv import load_dotenv

# Load .env variables into the environment once, at import time.
load_dotenv()

# Configure the root logger once, at import time.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

# Confidence threshold for escalation — defined here as the single source of truth.
# If the AI's confidence is below this number, the query is escalated to the ticketing system.
ESCALATION_THRESHOLD: float = 0.70