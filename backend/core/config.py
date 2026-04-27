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