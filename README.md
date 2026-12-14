# Colab Qwen2.5-Coder API

One-command setup to host **Qwen2.5-Coder 7B (`Q4_K_M`)** on Google Colab via Ollama and expose an authenticated **Anthropic + OpenAI compatible HTTPS API** for **Claude Code** and **ZCode**.

## Quick Start (Google Colab Terminal)

```bash
git clone https://github.com/<YOUR_USERNAME>/colab-qwen-api.git
cd colab-qwen-api
bash start.sh
```

`start.sh` will automatically:
1. Install `zstd` and `curl` (needed by Ollama's installer on fresh Colab runtimes).
2. Install and start Ollama (`32768` context length, Flash Attention enabled).
3. Pull `qwen2.5-coder:7b` (`Q4_K_M`).
4. Install `fastapi`, `uvicorn`, `httpx`, and `pinggy`.
5. Launch `qwen_api_proxy.py` (authenticated gateway on port `8000`) and `api_tunnel.py` (Pinggy HTTPS tunnel).
6. Print your **Model Name**, **API Key**, **Base URLs**, and ready-to-copy commands for **Claude Code** and **ZCode**.

## Optional Environment Overrides

```bash
QWEN_MODEL=qwen2.5-coder:14b OLLAMA_CONTEXT_LENGTH=32768 bash start.sh
```

## Notes
- **Tunnel refresh:** Free Pinggy tunnels expire after ~60 minutes. Run `bash start.sh` again to get a fresh URL (reuses the same `.qwen_api_key` if the runtime hasn't reset).
- **Avoid re-downloading the model across Colab resets:** Mount Google Drive and export `OLLAMA_MODELS=/content/drive/MyDrive/ollama_models` before running `bash start.sh`.
