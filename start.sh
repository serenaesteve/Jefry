#!/bin/bash
# Arranca el proyecto Jefry completo

set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "🚀 Iniciando Jefry..."

# 1. RAG Proxy
echo "  → Iniciando RAG proxy..."
cd "$PROJECT_DIR/rag-proxy"
python3 rag_proxy.py > /tmp/rag-proxy.log 2>&1 &
RAG_PID=$!
sleep 3

if ! kill -0 $RAG_PID 2>/dev/null; then
    echo "  ✗ Error al iniciar RAG proxy. Ver /tmp/rag-proxy.log"
    exit 1
fi
echo "  ✓ RAG proxy corriendo (PID $RAG_PID) en puerto 11435"

# 2. Picoclaw gateway
echo "  → Iniciando picoclaw gateway..."
/usr/local/bin/picoclaw-wa gateway > /tmp/picoclaw.log 2>&1 &
PCW_PID=$!
sleep 5

if ! kill -0 $PCW_PID 2>/dev/null; then
    echo "  ✗ Error al iniciar picoclaw. Ver /tmp/picoclaw.log"
    exit 1
fi
echo "  ✓ Picoclaw gateway corriendo (PID $PCW_PID)"

echo ""
echo "✅ Jefry está activo en WhatsApp"
echo "   Logs: /tmp/rag-proxy.log | /tmp/picoclaw.log"
echo "   Para parar: pkill -f 'rag_proxy|picoclaw-wa'"
