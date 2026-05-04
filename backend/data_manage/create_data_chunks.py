import os
import logging
# import core.config  # triggers load_dotenv() + logging setup (only the first time)
from langchain_community.document_loaders import DirectoryLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter


logger = logging.getLogger(__name__)

def get_processed_chunks(data_path = "./data/cleaned"):
    """Loads and splits documents from the specified directory."""
    logger.info(f"Loading files from {data_path}...")
    
    # 1. Load Documents
    loader = DirectoryLoader(data_path, glob="**/*.*", show_progress=True)
    docs = loader.load()
    
    # 2. Configure Chunking
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=100,
        add_start_index=True,
    )

    # 3. Create Chunks
    chunks = text_splitter.split_documents(docs)
    logger.info(f"Successfully split {len(docs)} files into {len(chunks)} chunks.")
    return chunks


# This part only runs if you run THIS file directly
if __name__ == "__main__":
    all_chunks = get_processed_chunks()
    if all_chunks:
        logger.info(f"Preview Metadata: {all_chunks[1].metadata}")