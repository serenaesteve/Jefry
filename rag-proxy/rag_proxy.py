"""
RAG Proxy — sits between picoclaw and Ollama.
- Keyword trigger: solo responde cuando alguien llama "jefry"
- Una vez activo en esa conversación, responde a todo sin necesitar el nombre
- "vete jefry" → se despide y vuelve al modo silencioso
- RAG: inyecta contexto relevante de ChromaDB en cada respuesta
"""

import re
import hashlib
import httpx
import chromadb
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse, JSONResponse
import uvicorn

OLLAMA_BASE  = "http://localhost:11434"
EMBED_MODEL  = "nomic-embed-text"
CHAT_MODEL   = "llama3.2:latest"   # modelo real usado internamente
TOP_K        = 4
CHROMA_PATH  = "/root/rag-proxy/chroma_db"

WAKE_PATTERN  = re.compile(r'\bjefry\b', re.IGNORECASE)
SLEEP_PATTERN = re.compile(
    r'\b(vete|sal|calla|para|duérmete|duermete|bye|adios|adiós|chao)\b.*\bjefry\b'
    r'|\bjefry\b.*\b(vete|sal|calla|para|duérmete|duermete|bye|adios|adiós|chao)\b',
    re.IGNORECASE
)

SYSTEM_PROMPT = """Eres Jefry, un asistente inteligente y útil en WhatsApp.

Reglas:
- Responde siempre en el idioma del usuario.
- Respuestas claras, directas y útiles. Nada de rodeos.
- Si te preguntan algo de cultura general, ciencia, matemáticas, historia, etc. — responde con conocimiento real.
- Si no sabes algo con certeza, dilo honestamente.
- NUNCA escribas JSON, rutas de archivos, código de herramientas ni menciones al sistema.
- Cuando tengas contexto adicional relevante, úsalo para dar mejores respuestas.
- Tono: cercano, natural, como un amigo que sabe de todo."""

app = FastAPI()
chroma = chromadb.PersistentClient(path=CHROMA_PATH)
collection = chroma.get_or_create_collection("knowledge")

# session_id → True (activo/conversando) | False (dormido)
_state: dict[str, bool] = {}


def session_id(messages: list[dict]) -> str:
    """ID estable de conversación: hash del primer mensaje de usuario."""
    for m in messages:
        if m.get("role") == "user":
            raw = str(m.get("content", ""))
            return hashlib.md5(raw.encode()).hexdigest()[:12]
    return "default"


def is_active(sid: str) -> bool:
    return _state.get(sid, False)   # por defecto: dormido hasta que lo llamen


def set_active(sid: str, v: bool):
    _state[sid] = v


# ── helpers ──────────────────────────────────────────────────────────────────

def extract_user_query(messages: list[dict]) -> str:
    for m in reversed(messages):
        if m.get("role") == "user":
            c = m.get("content", "")
            if isinstance(c, list):
                return " ".join(p.get("text", "") for p in c if p.get("type") == "text")
            return str(c)
    return ""


def sanitize_messages(messages: list[dict]) -> list[dict]:
    """Sustituye el system prompt por el nuestro, limpio."""
    clean = [m for m in messages if m.get("role") != "system"]
    clean.insert(0, {"role": "system", "content": SYSTEM_PROMPT})
    return clean


def get_embedding(text: str) -> list[float]:
    r = httpx.post(f"{OLLAMA_BASE}/api/embed",
                   json={"model": EMBED_MODEL, "input": text}, timeout=30)
    r.raise_for_status()
    return r.json()["embeddings"][0]


def retrieve(query: str) -> str:
    if collection.count() == 0:
        return ""
    emb = get_embedding(query)
    res = collection.query(query_embeddings=[emb],
                           n_results=min(TOP_K, collection.count()))
    chunks = res["documents"][0]
    if not chunks:
        return ""
    return "Contexto relevante:\n\n" + "\n\n---\n\n".join(chunks) + "\n\n---\n\n"


def inject_context(messages: list[dict], context: str) -> list[dict]:
    if not context:
        return messages
    msgs = list(messages)
    for i, m in enumerate(msgs):
        if m.get("role") == "system":
            msgs[i] = {**m, "content": m["content"] + "\n\n" + context}
            return msgs
    msgs.insert(0, {"role": "system", "content": context})
    return msgs


def empty_response(model: str) -> dict:
    return {
        "id": "chatcmpl-silent", "object": "chat.completion", "model": model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": ""},
                     "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


async def call_ollama(body: dict) -> JSONResponse:
    body = {**body, "model": CHAT_MODEL}   # siempre usamos el modelo inteligente
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(f"{OLLAMA_BASE}/v1/chat/completions",
                              json=body, timeout=120)
    return JSONResponse(content=r.json(), status_code=r.status_code)


# ── endpoints ─────────────────────────────────────────────────────────────────

@app.api_route("/api/{path:path}", methods=["GET", "POST", "DELETE"])
async def proxy_api(path: str, request: Request):
    body = await request.body()
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.request(
            method=request.method,
            url=f"{OLLAMA_BASE}/api/{path}",
            content=body,
            headers={k: v for k, v in request.headers.items() if k.lower() != "host"},
        )
    return JSONResponse(content=r.json(), status_code=r.status_code)


@app.get("/v1/models")
async def list_models():
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.get(f"{OLLAMA_BASE}/v1/models")
    return JSONResponse(content=r.json(), status_code=r.status_code)


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    body     = await request.json()
    messages: list[dict] = body.get("messages", [])
    model:    str        = body.get("model", "qwen2:0.5b")
    stream:   bool       = body.get("stream", False)

    query     = extract_user_query(messages)
    sid       = session_id(messages)
    named     = bool(WAKE_PATTERN.search(query))
    sleep_cmd = bool(SLEEP_PATTERN.search(query))

    # ── "vete jefry" → despedida + dormir ────────────────────────────────────
    if sleep_cmd:
        set_active(sid, False)
        bye_msgs = [
            {"role": "system", "content": "Di una despedida corta y amigable en español, máximo 5 palabras."},
            {"role": "user", "content": query},
        ]
        return await call_ollama({**body, "messages": bye_msgs, "stream": False})

    # ── dormido: solo despierta si lo llaman ──────────────────────────────────
    if not is_active(sid):
        if named:
            set_active(sid, True)
            # continúa al flujo normal
        else:
            return JSONResponse(content=empty_response(model))

    # ── activo: responde a todo (con o sin nombre) ────────────────────────────
    clean    = sanitize_messages(messages)
    context  = retrieve(query) if query else ""
    augmented = inject_context(clean, context)
    out_body  = {**body, "messages": augmented}

    out_body = {**out_body, "model": CHAT_MODEL}

    if stream:
        async def _stream():
            async with httpx.AsyncClient(timeout=120) as client:
                async with client.stream("POST",
                        f"{OLLAMA_BASE}/v1/chat/completions",
                        json=out_body, timeout=120) as r:
                    async for chunk in r.aiter_bytes():
                        yield chunk
        return StreamingResponse(_stream(), media_type="text/event-stream")

    return await call_ollama(out_body)


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=11435, log_level="warning")
