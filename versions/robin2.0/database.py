from langchain_qdrant import QdrantVectorStore
from langchain_ollama import OllamaEmbeddings
from qdrant_client import QdrantClient, models
from config import (
    REPO_COLLECTION, BOOK_COLLECTION, MEM_COLLECTION,
    QDRANT_URL, OLLAMA_BASE_URL, EMBED_MODEL,
)

# ============================================================
# LAZY INITIALIZATION (Non-blocking startup)
# ============================================================

_embeddings = None
_client = None
_repo_vault = None
_book_vault = None
_initialized_collections = set()

def get_embeddings():
    """Lazy-load embeddings on first use."""
    global _embeddings
    if _embeddings is None:
        print("🔌 Initializing Embeddings (Ollama)…")
        _embeddings = OllamaEmbeddings(
            model=EMBED_MODEL,
            base_url=OLLAMA_BASE_URL
        )
    return _embeddings

def get_qdrant_client():
    """Lazy-load Qdrant connection on first use."""
    global _client
    if _client is None:
        print("🔌 Connecting to Qdrant…")
        _client = QdrantClient(url=QDRANT_URL)
    return _client

def ensure_collection_exists(collection_name, vector_size=768):
    """Ensure collection exists with caching to avoid repeated checks."""
    if collection_name in _initialized_collections:
        return

    try:
        client = get_qdrant_client()
        if not client.collection_exists(collection_name):
            print(f"⚠️ Collection '{collection_name}' missing. Creating…")
            client.create_collection(
                collection_name=collection_name,
                vectors_config=models.VectorParams(
                    size=vector_size,
                    distance=models.Distance.COSINE
                )
            )
            print(f"✅ Created '{collection_name}'.")
        else:
            print(f"✅ Collection '{collection_name}' ready.")
        _initialized_collections.add(collection_name)
    except Exception as e:
        print(f"❌ DB Connection Error: {e}")

def get_repo_vault():
    """Lazy-load repo vault on first use."""
    global _repo_vault
    if _repo_vault is None:
        ensure_collection_exists(REPO_COLLECTION)
        _repo_vault = QdrantVectorStore(
            client=get_qdrant_client(),
            collection_name=REPO_COLLECTION,
            embedding=get_embeddings()
        )
    return _repo_vault

def get_book_vault():
    """Lazy-load book vault on first use."""
    global _book_vault
    if _book_vault is None:
        ensure_collection_exists(BOOK_COLLECTION)
        _book_vault = QdrantVectorStore(
            client=get_qdrant_client(),
            collection_name=BOOK_COLLECTION,
            embedding=get_embeddings()
        )
    return _book_vault

# ============================================================
# BACKWARD COMPATIBILITY EXPORTS
# ============================================================

embeddings = None
client = None
repo_vault = None
book_vault = None

def __getattr__(name):
    """Module-level __getattr__ for lazy loading on first access."""
    if name == "embeddings":
        return get_embeddings()
    elif name == "client":
        return get_qdrant_client()
    elif name == "repo_vault":
        return get_repo_vault()
    elif name == "book_vault":
        return get_book_vault()
    raise AttributeError(f"module '{__name__}' has no attribute '{name}'")