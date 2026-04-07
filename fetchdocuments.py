import boto3 #official AWS SDK for Python (Boto3) to interact with AWS services, including S3.
import logging #for structured logging of the download process.
import os #provides a way of using operating system dependent functionality, such as file and directory operations.
from dotenv import load_dotenv #to load environment variables from a .env file, which is useful for keeping sensitive information like AWS credentials out of the codebase. 
from clean_docs import main as clean_main

load_dotenv() #loads environment variables from a .env file into the system's environment variables, allowing you to keep sensitive information like AWS credentials out of your codebase.

logger = logging.getLogger(__name__)

BUCKET_NAME = 'mda-helpdesk-poc-docs' #S3 bucket name where the data is stored.
DOWNLOAD_DIR = 'data/raw' #local directory where the downloaded files will be stored.

def download_pdfs_from_s3(): #function to download PDF files from the specified S3 bucket.
    os.makedirs(DOWNLOAD_DIR, exist_ok=True) #create the download directory if it doesn't exist.

<<<<<<< HEAD
    print("Connecting to AWS S3...")
    s3 = boto3.client('s3', region_name=os.getenv('AWS_DEFAULT_REGION')) #create an S3 client to interact with the S3 service.
=======
    logger.info("Connecting to AWS S3...")
    s3 = boto3.client('s3') #create an S3 client to interact with the S3 service.
>>>>>>> bec5c57 (added and used dotenv to access s3 bucket name for better security and replaced normal print statements with logger)

    try:
        response = s3.list_objects_v2(Bucket=BUCKET_NAME) #Listing the objects in the specified S3 bucket.

        # Check if the bucket is empty
        if 'Contents' not in response:
            logger.info(f"The bucket '{BUCKET_NAME}' is currently empty.")
            return
        
        #Looping thorught the items in bucket to get all the raw data files.
        file_fetched_count = 0 #counter to keep track of how many files have been fetched.
        for obj in response['Contents']:
            file_key = obj['Key']
            local_file_path = os.path.join(DOWNLOAD_DIR, file_key) # create a local file path for the fetched documents
            
            # Grab the directory part of the path and create it if it doesn't exist
            local_file_dir = os.path.dirname(local_file_path)
            os.makedirs(local_file_dir, exist_ok=True)

            logger.info(f"Downloading: {file_key}...")

            s3.download_file(BUCKET_NAME, file_key, local_file_path) #getting the file from S3 and saving it to the local directory.
            file_fetched_count += 1 #counting the number of fetched files.
            
        logger.info(f"\nSuccess! Downloaded {file_fetched_count} PDF(s) to the '{DOWNLOAD_DIR}' folder.")

    #Error Handling
    except Exception as e:
        logger.error(f"An error occurred: {e}")

if __name__ == "__main__":
    download_pdfs_from_s3() #calling the function to start the download process.
    clean_main() #calling the main function from clean_docs.py to start the cleaning process right after the download is complete.

            