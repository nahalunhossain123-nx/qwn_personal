#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODEL="${QWEN_MODEL:-qwen2.5-coder:7b}"
PORT="${API_PORT:-8000}"
CTX="${OLLAMA_CONTEXT_LENGTH:-32768}"

echo "[1/6] Checking system packages (zstd, curl)..."
if ! command -v zstd >/dev/null 2>&1 || ! command -v curl >/dev/null 2>&1; then
  apt-get update -qq
  apt-get install -y -qq zstd curl >/dev/null
fi

echo "[2/6] Checking Ollama installation..."
if ! command -v ollama >/dev/null 2>&1; then
  curl -fsSL https://ollama.com/install.sh | sh
fi

echo "[3/6] Starting Ollama server (context=${CTX})..."
if ! pgrep -x ollama >/dev/null 2>&1; then
  OLLAMA_CONTEXT_LENGTH="$CTX" OLLAMA_FLASH_ATTENTION=1 \
    nohup ollama serve > "$SCRIPT_DIR/ollama.log" 2>&1 < /dev/null &
fi

for _ in $(seq 1 20); do
  if curl -sf http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
curl -sf http://127.0.0.1:11434/api/tags >/dev/null 2>&1 || {
  echo "ERROR: Ollama failed to start. Check $SCRIPT_DIR/ollama.log:"
  cat "$SCRIPT_DIR/ollama.log" || true
  exit 1
}

echo "[4/6] Ensuring model '$MODEL' is available..."
if ! ollama list | awk '{print $1}' | grep -Fxq "$MODEL"; then
  ollama pull "$MODEL"
fi

echo "[5/6] Installing Python API dependencies..."
if ! python3 -c "import fastapi, uvicorn, httpx, pinggy" 2>/dev/null; then
  pip install -q fastapi uvicorn httpx pinggy
fi

echo "[6/6] Launching authenticated API gateway & HTTPS tunnel..."
rm -f "$SCRIPT_DIR/api_info.txt"
pkill -f '[u]vicorn qwen_api_proxy' || true
pkill -f '[a]pi_tunnel.py' || true
sleep 1

cd "$SCRIPT_DIR"
QWEN_MODEL="$MODEL" nohup uvicorn qwen_api_proxy:app --host 127.0.0.1 --port "$PORT" > "$SCRIPT_DIR/proxy.log" 2>&1 < /dev/null &

for _ in $(seq 1 20); do
  if curl -sf "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done
curl -sf "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1 || {
  echo "ERROR: API proxy failed to start. Check $SCRIPT_DIR/proxy.log:"
  cat "$SCRIPT_DIR/proxy.log" || true
  exit 1
}

API_PORT="$PORT" QWEN_MODEL="$MODEL" nohup python3 "$SCRIPT_DIR/api_tunnel.py" > "$SCRIPT_DIR/api_tunnel.log" 2>&1 < /dev/null &

for _ in $(seq 1 20); do
  if [ -s "$SCRIPT_DIR/api_info.txt" ]; then
    break
  fi
  sleep 1
done

if [ ! -s "$SCRIPT_DIR/api_info.txt" ]; then
  echo "ERROR: Tunnel failed to start. Check $SCRIPT_DIR/api_tunnel.log:"
  cat "$SCRIPT_DIR/api_tunnel.log" || true
  exit 1
fi

URL="$(grep '^URL=' "$SCRIPT_DIR/api_info.txt" | cut -d= -f2-)"
API_KEY="$(grep '^API_KEY=' "$SCRIPT_DIR/api_info.txt" | cut -d= -f2-)"

echo ""
echo "=================================================================="
echo "  QWEN COLAB API IS LIVE!"
echo "=================================================================="
echo "  Model Name        : $MODEL"
echo "  API Key           : $API_KEY"
echo "  Anthropic Base URL: $URL"
echo "  OpenAI Base URL   : $URL/v1"
echo "=================================================================="
echo ""
echo "--- Claude Code (Windows PowerShell) ---"
echo "\$env:ANTHROPIC_BASE_URL = \"$URL\""
echo "\$env:ANTHROPIC_AUTH_TOKEN = \"$API_KEY\""
echo "\$env:ANTHROPIC_API_KEY = \"\""
echo "\$env:CLAUDE_CODE_MAX_CONTEXT_TOKENS = \"$CTX\""
echo "claude --model $MODEL"
echo ""
echo "--- Claude Code (macOS / Linux / Git Bash) ---"
echo "export ANTHROPIC_BASE_URL=\"$URL\""
echo "export ANTHROPIC_AUTH_TOKEN=\"$API_KEY\""
echo "export ANTHROPIC_API_KEY=\"\""
echo "export CLAUDE_CODE_MAX_CONTEXT_TOKENS=\"$CTX\""
echo "claude --model $MODEL"
echo ""
echo "--- ZCode (Custom Provider Settings) ---"
echo "  Provider Format : OpenAI-compatible (/chat/completions) OR Anthropic"
echo "  Base URL        : $URL/v1   (or $URL for Anthropic format)"
echo "  API Key         : $API_KEY"
echo "  Model ID        : $MODEL"
echo ""
echo "Note: Free Pinggy tunnels expire after ~60 mins. Re-run 'bash start.sh' to refresh."
