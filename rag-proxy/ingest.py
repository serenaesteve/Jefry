"""
Ingest documents into ChromaDB.
Usage:
  python ingest.py docs/           # ingest all .txt/.md files in a folder
  python ingest.py docs/file.txt   # ingest a single file
  python ingest.py --list          # list stored chunks
  python ingest.py --clear         # wipe the collection
"""

import sys
import os
import hashlib
import httpx
import chromadb

OLLAMA_BASE = "http://localhost:11434"
EMBED_MODEL = "nomic-embed-text"
CHROMA_PATH = "/root/rag-proxy/chroma_db"
CHUNK_SIZE = 500
CHUNK_OVERLAP = 50

chroma = chromadb.PersistentClient(path=CHROMA_PATH)
collection = chroma.get_or_create_collection("knowledge")


def embed(text: str) -> list[float]:
    resp = httpx.post(
        f"{OLLAMA_BASE}/api/embed",
        json={"model": EMBED_MODEL, "input": text},
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["embeddings"][0]


def chunk_text(text: str) -> list[str]:
    words = text.split()
    chunks, i = [], 0
    while i < len(words):
        chunk = " ".join(words[i:i + CHUNK_SIZE])
        chunks.append(chunk)
        i += CHUNK_SIZE - CHUNK_OVERLAP
    return [c for c in chunks if c.strip()]


def ingest_file(path: str):
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        text = f.read()
    chunks = chunk_text(text)
    print(f"  {path}: {len(chunks)} chunks")
    for j, chunk in enumerate(chunks):
        doc_id = hashlib.md5(f"{path}:{j}:{chunk[:50]}".encode()).hexdigest()
        vec = embed(chunk)
        collection.upsert(
            ids=[doc_id],
            embeddings=[vec],
            documents=[chunk],
            metadatas=[{"source": path, "chunk": j}],
        )
    print(f"  ✓ ingested {len(chunks)} chunks from {os.path.basename(path)}")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return

    arg = sys.argv[1]

    if arg == "--list":
        count = collection.count()
        print(f"Total chunks in DB: {count}")
        if count > 0:
            results = collection.get(limit=10, include=["metadatas", "documents"])
            for i, (doc, meta) in enumerate(zip(results["documents"], results["metadatas"])):
                print(f"\n[{i+1}] source={meta.get('source')} chunk={meta.get('chunk')}")
                print(f"  {doc[:120]}...")
        return

    if arg == "--clear":
        chroma.delete_collection("knowledge")
        chroma.get_or_create_collection("knowledge")
        print("Collection cleared.")
        return

    # Ingest file or directory
    paths = []
    if os.path.isdir(arg):
        for root, _, files in os.walk(arg):
            for fname in files:
                if fname.endswith((".txt", ".md", ".rst", ".csv")):
                    paths.append(os.path.join(root, fname))
    elif os.path.isfile(arg):
        paths = [arg]
    else:
        print(f"Error: {arg} is not a file or directory")
        return

    print(f"Ingesting {len(paths)} file(s)...")
    for path in paths:
        ingest_file(path)
    print(f"\nDone. Total chunks in DB: {collection.count()}")


if __name__ == "__main__":
    main()
