import os  # For accessing environment variables
import logging  # For structured logging of the upload process
from dotenv import load_dotenv      # For loading environment variables from a .env file
import boto3  # AWS SDK for Python to interact with S3
import json  # For converting Python objects to JSON format
import io  # For handling in-memory file operations
import os  # For file and directory operations
import shutil  # For high-level file operations like copying and moving files
from datetime import datetime  # For timestamping the S3 keys
from dotenv import load_dotenv #to load environment variables from a .env file, which is useful for keeping sensitive information like AWS credentials out of the codebase. 
from create_data_chunks import get_processed_chunks # Import the function to get processed chunks from create_data_chunks.py

<<<<<<< HEAD
load_dotenv() # Load environment variables from the .env file
=======
# Load secrets from .env
load_dotenv()

# Setup the structured logger
logging.basicConfig(
    level=logging.INFO, 
    format="%(asctime)s [%(levelname)s] %(message)s", 
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger(__name__)
>>>>>>> bec5c57 (added and used dotenv to access s3 bucket name for better security and replaced normal print statements with logger)

# Initialize the S3 client
s3_client = boto3.client('s3', region_name=os.getenv('AWS_REGION'))  # Ensure AWS_REGION is set in your environment variables

BUCKET_NAME = os.getenv("S3_BUCKET_NAME") # Get the bucket name from environment variables

def upload_chunks_to_s3(chunks, bucket):
    """
    Groups chunks by their source file and uploads them as JSON to S3.
    """
<<<<<<< HEAD
    print(f"Starting upload of {len(chunks)} chunks to S3...")


=======
    logger.info(f"Starting upload of {len(chunks)} chunks to S3...")
>>>>>>> bec5c57 (added and used dotenv to access s3 bucket name for better security and replaced normal print statements with logger)
    
    for i, chunk in enumerate(chunks):
        # Create a unique filename for each chunk or group
        # We use metadata to keep track of the original source
        source_name = chunk.metadata.get('source', f'chunk_{i}').split('/')[-1] # Extract just the filename from the source path
        source_name = source_name.rsplit('.', 1)[0] # Remove the file extension
        s3_key = f"ingestion/{source_name}.json" # S3 key with source name, and chunk index
        
        # Prepare the data payload
        payload = {
            "content": chunk.page_content,
            "metadata": chunk.metadata
        }
        
        # Upload directly from memory to S3
        s3_client.put_object(
            Bucket=bucket,
            Key=s3_key,
            Body=json.dumps(payload),
            ContentType='application/json'
        )
        
    logger.info(f"Successfully uploaded all chunks to s3://{bucket}/ingestion/")

def main():
    chunks_to_upload = get_processed_chunks() #getting the processed chunks from create_data_chunks.py
    upload_chunks_to_s3(chunks_to_upload, BUCKET_NAME) #calling the upload function to upload the chunks to S3
    if os.path.exists("data"):
        shutil.rmtree("data")
        print("Local data folder deleted successfully.")
    else:   
        print("Data folder does not exist.")

if __name__ == "__main__":
    main()
