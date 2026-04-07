import boto3  # AWS SDK for Python to interact with S3
import json  # For converting Python objects to JSON format
import io  # For handling in-memory file operations
import os  # For file and directory operations
import shutil  # For high-level file operations like copying and moving files
from datetime import datetime  # For timestamping the S3 keys
from create_data_chunks import get_processed_chunks # Import the function to get processed chunks from create_data_chunks.py

# Initialize the S3 client
s3_client = boto3.client('s3')

BUCKET_NAME = "mda-helpdesk-poc-docs" # Replace with your bucket name

def upload_chunks_to_s3(chunks, bucket):
    """
    Groups chunks by their source file and uploads them as JSON to S3.
    """
    print(f"Starting upload of {len(chunks)} chunks to S3...")
    
    for i, chunk in enumerate(chunks):
        # Create a unique filename for each chunk or group
        # We use metadata to keep track of the original source
        source_name = chunk.metadata.get('source', f'chunk_{i}').split('/')[-1] # Extract just the filename from the source path
        s3_key = f"ingestion/{source_name}_{i}.json" # S3 key with timestamp, source name, and chunk index
        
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
        
    print(f"Successfully uploaded all chunks to s3://{bucket}/ingestion/")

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
