"""Personal file ingestion helper for Streamlit sidebar uploads."""

import os
import logging
from pathlib import Path
from typing import Iterable

from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter

from config import USER_ID
from memory_engine import get_mem_client

logger = logging.getLogger("Robin.PersonalIngest")

PERSONAL_DATA_DIR = Path("personal_data")


def ingest_p_files(uploaded_files: Iterable) -> int:
    """Save uploaded personal notes (.txt, .md, .pdf) and index them into Mem0.

    Returns the number of chunks successfully synced.
    """
    if not uploaded_files:
        return 0

    client = get_mem_client()
    if not client:
        raise RuntimeError("Mem0 client is unavailable. Check Qdrant/Ollama/Neo4j services.")

    PERSONAL_DATA_DIR.mkdir(parents=True, exist_ok=True)
    docs = []

    for uploaded in uploaded_files:
        filename = os.path.basename(uploaded.name)
        dest_path = PERSONAL_DATA_DIR / filename
        dest_path.write_bytes(uploaded.getvalue())

        ext = dest_path.suffix.lower()
        try:
            if ext == ".pdf":
                docs.extend(PyPDFLoader(str(dest_path)).load())
            else:
                docs.extend(TextLoader(str(dest_path), encoding="utf-8").load())
        except Exception as exc:
            logger.warning("Failed to load %s: %s", filename, exc)

    if not docs:
        return 0

    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)
    chunks = splitter.split_documents(docs)

    synced = 0
    for chunk in chunks:
        src = os.path.basename(chunk.metadata.get("source", "uploaded_file"))
        memory_content = f"Information from {src}: {chunk.page_content}"
        try:
            client.add(memory_content, user_id=USER_ID)
            synced += 1
        except Exception as exc:
            logger.warning("Failed to sync chunk from %s: %s", src, exc)

    return synced
