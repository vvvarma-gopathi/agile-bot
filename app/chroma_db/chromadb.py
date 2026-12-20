import os
import chromadb

# Embedded (PersistentClient) is only safe when ONE process touches the store.
# The API (RAG queries) and the Celery worker (writes) are separate processes, so
# run Chroma as a server and set Chroma_host / Chroma_port in .env:
#     chroma run --path app/chroma_bd --port 8001
CHROMA_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "chroma_bd")
COLLECTION_NAME = "agilebot_collection"


def get_client():
    host = os.getenv("Chroma_host")
    if host:
        return chromadb.HttpClient(host=host, port=int(os.getenv("Chroma_port") or "8001"))
    return chromadb.PersistentClient(path=CHROMA_PATH)


def get_collection():
    """Open a handle each call (cheap) so a long-lived process never holds a stale one."""
    return get_client().get_or_create_collection(name=COLLECTION_NAME)
