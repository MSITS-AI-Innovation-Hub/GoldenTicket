# Note before running this code. It will make a dublicate entry in OpenSearch if you run it multiple times without changing the file names in S3. You can either clear the OpenSearch index before each run.
import os
import json
import boto3
from dotenv import load_dotenv
from opensearchpy import OpenSearch, RequestsHttpConnection, AWSV4SignerAuth

load_dotenv() 

# --- AWS Configuration ---
REGION = os.getenv('AWS_DEFAULT_REGION') 
BUCKET_NAME = os.getenv('S3_BUCKET_NAME')
HOST = os.getenv('OPENSEARCH_ENDPOINT')

if not REGION or not BUCKET_NAME or not HOST:
    raise ValueError("Missing credentials in .env file. Please check REGION, BUCKET_NAME, and OPENSEARCH_ENDPOINT.")

# 1. Initialize standard AWS clients
s3_client = boto3.client('s3', region_name=REGION)
bedrock_client = boto3.client('bedrock-runtime', region_name=REGION)

# 2. Initialize OpenSearch Serverless Client with AWS Signature Version 4
credentials = boto3.Session().get_credentials()
auth = AWSV4SignerAuth(credentials, REGION, 'aoss') # 'aoss' is the service code for Serverless

os_client = OpenSearch(
    hosts = [{'host': HOST, 'port': 443}],
    http_auth = auth,
    use_ssl = True,
    verify_certs = True,
    connection_class = RequestsHttpConnection,
    pool_maxsize = 20
)

PREFIX = 'ingestion/' 
INDEX_NAME = 'helpdesk-docs-index' # The name of the table in OpenSearch

def generate_titan_embedding(text):
    """Sends the text to Amazon Bedrock and returns the vector array."""
    request_body = json.dumps({
        "inputText": text,
        "dimensions": 1024,
        "normalize": True
    })
    
    try:
        response = bedrock_client.invoke_model(
            body=request_body,
            modelId='amazon.titan-embed-text-v2:0',
            accept='application/json',
            contentType='application/json'
        )
        response_body = json.loads(response.get('body').read())
        return response_body.get('embedding')
    except Exception as e:
        print(f"      [!] Error invoking Bedrock: {e}")
        return None

def process_ingestion_folder():
    print(f"=== Starting RAG Ingestion Pipeline ===")
    print(f"Source: s3://{BUCKET_NAME}/{PREFIX}")
    print(f"Destination: {INDEX_NAME} (OpenSearch)\n")
    
    paginator = s3_client.get_paginator('list_objects_v2')
    pages = paginator.paginate(Bucket=BUCKET_NAME, Prefix=PREFIX)
    
    processed_count = 0
    error_count = 0

    for page in pages:
        if 'Contents' not in page:
            print("No files found in this prefix.")
            return

        for obj in page['Contents']:
            file_key = obj['Key']
            
            if not file_key.endswith('.json'):
                continue
                
            print(f"[*] Processing: {file_key}")
            
            try:
                # A. Fetch from S3
                response = s3_client.get_object(Bucket=BUCKET_NAME, Key=file_key)
                file_content = response['Body'].read().decode('utf-8')
                chunk_data = json.loads(file_content)
                
                text_to_embed = chunk_data.get("content", "")
                
                if not text_to_embed:
                    print(f"      [!] Skipping: No 'content' field found.")
                    error_count += 1
                    continue
                
                # B. Generate Embedding
                vector = generate_titan_embedding(text_to_embed)
                
                if vector:
                    print(f"      [+] Vector generated ({len(vector)} dims). Indexing to OpenSearch...")
                    
                    # C. Construct the final document payload
                    document = {
                        "text_content": text_to_embed,
                        "embedding_vector": vector,
                        # Pass along the S3 metadata so you can filter/cite sources later
                        "source": chunk_data.get("metadata", {}).get("source", file_key),
                        "start_index": chunk_data.get("metadata", {}).get("start_index", 0)
                    }
                    
                    # D. Push to OpenSearch Serverless
                    os_response = os_client.index(
                        index=INDEX_NAME,
                        body=document
                    )
                    
                    print(f"      [+] Successfully indexed! ID: {os_response['_id']}")
                    processed_count += 1
                else:
                    error_count += 1
                    
            except Exception as e:
                print(f"      [!] Error processing {file_key}: {e}")
                error_count += 1

    print("\n=== Pipeline Complete ===")
    print(f"Total Successfully Indexed: {processed_count}")
    print(f"Total Errors/Skipped: {error_count}")

def setup_opensearch_index():
    """Creates the index with explicit k-NN mappings if it doesn't exist."""
    
    # Check if the index already exists
    if os_client.indices.exists(index=INDEX_NAME):
        print(f"[*] Index '{INDEX_NAME}' already exists. Skipping creation.")
        return

    print(f"[*] Creating index '{INDEX_NAME}' with k-NN vector mapping...")
    
    index_body = {
        "settings": {
            "index.knn": True # This is mandatory to enable the vector search engine
        },
        "mappings": {
            "properties": {
                "embedding_vector": {
                    "type": "knn_vector",
                    "dimension": 1024, # Matches the Titan v2 output
                    "method": {
                        "name": "hnsw",             # Hierarchical Navigable Small World (fast search algorithm)
                        "engine": "nmslib",         # The underlying library handling the vectors
                        "space_type": "cosinesimil" # How similarity is measured between vectors
                    }
                },
                "text_content": {
                    "type": "text"
                },
                "source": {
                    "type": "keyword" # Keyword is better for exact-match filtering later
                },
                "start_index": {
                    "type": "integer"
                }
            }
        }
    }
    
    try:
        response = os_client.indices.create(index=INDEX_NAME, body=index_body)
        print(f"      [+] Index created successfully: {response}")
    except Exception as e:
        print(f"      [!] Failed to create index: {e}")

if __name__ == "__main__":
    setup_opensearch_index()
    process_ingestion_folder()