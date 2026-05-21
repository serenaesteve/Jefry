# Jefry 🤖

Asistente IA conectado a WhatsApp, construido sobre [picoclaw](https://github.com/sipeed/picoclaw) con arquitectura RAG.

## Arquitectura

```
WhatsApp → picoclaw (:18790) → RAG Proxy (:11435) → Ollama (:11434)
                                      ↕
                               ChromaDB (vectores)
                                      ↕
                          nomic-embed-text (embeddings)
```

## Comportamiento

- **Solo responde cuando lo llaman por su nombre** (`jefry hola`)
- **Una vez activo**, responde a todos los mensajes sin necesitar el nombre
- **`vete jefry`** → se despide y vuelve al modo silencioso
- **RAG**: usa documentos propios como base de conocimiento
- **Modelo**: `llama3.2:3B` vía Ollama (funciona en CPU)

## Requisitos

- Python 3.10+
- [Ollama](https://ollama.com) con los modelos:
  ```bash
  ollama pull llama3.2
  ollama pull nomic-embed-text
  ```
- picoclaw compilado con soporte WhatsApp nativo (ver `patches/`)

## Instalación

```bash
pip install -r requirements.txt
picoclaw-wa onboard
cp config.example.json ~/.picoclaw/config.json
cp workspace/AGENT.md ~/.picoclaw/workspace/
cp workspace/SOUL.md ~/.picoclaw/workspace/
cd rag-proxy && python3 ingest.py docs/
picoclaw-wa gateway   # escanear QR con WhatsApp
```

## Uso diario

```bash
bash start.sh                          # arrancar todo
pkill -f 'rag_proxy|picoclaw-wa'       # parar
python3 rag-proxy/ingest.py docs/      # añadir conocimiento
```

## Estructura

```
Jefry/
├── rag-proxy/
│   ├── rag_proxy.py      # Proxy RAG + trigger por nombre
│   ├── ingest.py         # Ingesta de documentos
│   └── docs/             # Base de conocimiento (.txt/.md)
├── workspace/
│   ├── AGENT.md          # Personalidad del agente
│   └── SOUL.md           # Estilo de comunicación
├── patches/
│   └── picoclaw.patch    # Parches aplicados a picoclaw
├── config.example.json
├── requirements.txt
├── start.sh
└── README.md
```
