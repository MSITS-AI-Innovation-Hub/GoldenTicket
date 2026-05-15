import os #importing os module to handle file paths and directories
import re # Regular expression module for pattern matching in text processing
import logging #importing logging module to handle logging
# import core.config  # triggers load_dotenv() + logging setup (only the first time)
from docx import Document

from uploading_chunks_to_s3 import main as upload_s3_main # Importing the main function from uploading_chunks_to_s3.py to implement chunking then uploading chunks in S3 right after the cleaning process

logger = logging.getLogger(__name__)

RAW_DIR = 'data/raw' # Directory containing raw documents fetched from S3
CLEANED_DIR = 'data/cleaned' # Directory to store cleaned documents

def clean_text(text): #function to clean text by removing extra whitespace and newlines
    if text is None:
        return ""
    
    text = text.replace('“', '"').replace('”', '"').replace("‘", "'").replace("’", "'") #Replace weird smart quotes and apostrophes with standard ones
    text = re.sub(r'[^\x00-\x7F]+', ' ', text) # Remove non-ASCII characters
    text = re.sub(r'[\n\t\r]+', ' ', text) # Replace newlines, tabs, and carriage returns with a single space
    text = re.sub(r'\s+', ' ', text) # Replace multiple spaces with a

    return text.strip() # Remove leading and trailing whitespace

def process_documents(): #processing the raw documents
    os.makedirs(CLEANED_DIR, exist_ok=True) #if no folder exists, create a cleaned directory to store the cleaned documents
    processed_count = 0 #keep track of how many documents have been processed

    logger.info("Scanning for documents...")

    for root, dirs, files in os.walk(RAW_DIR): #checking through the raw directory which might have multiple subdirectories
        for file in files:
            if file.lower().endswith('.docx'): #only process .docx files
                raw_file_path = os.path.join(root, file) #get the full path of the raw document
                
                logger.info(f"Processing: {raw_file_path}...")

                try:
                    doc = Document(raw_file_path) # Load the .docx file using python-docx
                    full_text = [] # List to hold the cleaned paragraphs
                    for para in doc.paragraphs:
                        text = para.text or ""  # Ensure text is a string
                        if text.strip(): # Ignore completely empty paragraphs
                            full_text.append(text) # Append the paragraph text to the list
                    
                    
                    combined_text = " ".join(full_text) # Join all paragraphs into one giant string
                    normalized_text = clean_text(combined_text) # Clean the combined text using the clean_text function created above

                    # Skip if the document was basically empty
                    if not normalized_text:
                        logger.warning(f"  -> Skipped (No usable text found).")
                        continue

                    new_filename = file.replace('.docx', '.txt') # Change the file extension to .txt for the cleaned version
                    cleaned_file_path = os.path.join(CLEANED_DIR, new_filename) # Create the full path for the cleaned document
                    
                    with open(cleaned_file_path, 'w', encoding='utf-8') as f: # Open the cleaned file for writing
                        f.write(normalized_text) # Write the cleaned text to the new file

                    processed_count += 1 # Increment the count of processed documents

                except Exception as e:
                    logger.error(f"Error processing {file}: {e}")

    logger.info(f"\nSuccess! Cleaned and saved {processed_count} documents to '{CLEANED_DIR}'.")

def main():
    if os.path.exists(RAW_DIR) and os.path.isdir(RAW_DIR): # Check if the raw directory exists and is a directory
        process_documents() # Call the function to process the documents
        print("Now running create_data_chunks")
        upload_s3_main() # Call the main function from uploading_chunks_to_s3.py to implement chunking then uploading chunks in S3 right after the cleaning process
    else:
        print("Directory does NOT exist") # If the raw directory doesn't exist, print a message indicating that the directory is missing

if __name__ == "__main__":
    main() # Call the main function to start the document processing workflow
