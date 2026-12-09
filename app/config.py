"""Settings, read from environment variables. Nothing secret has a default value.

For a local run the same settings can sit in a file called .env next to this
project (see .env.example). Real environment variables win over the file.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        name, equals, value = line.partition("=")
        if equals and not name.strip().startswith("#"):
            os.environ.setdefault(name.strip(), value.strip())

# The model server (Ollama). A gateway in front of it needs an API key; a tunnel or a local Ollama needs none.
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_API_KEY = os.environ.get("OLLAMA_API_KEY", "")
CHAT_MODEL = os.environ.get("CHAT_MODEL", "gemma4:26b-a4b")      # writes the answer
EMBED_MODEL = os.environ.get("EMBED_MODEL", "bge-m3")            # turns text into 1024 numbers for search
MODEL_TIMEOUT_S = float(os.environ.get("MODEL_TIMEOUT_S", "120"))
# How much text the chat model is loaded for, in tokens. A prompt here is under 2,000 tokens, so this
# is not about room. It must be the same number the other apps on the shared model server ask for:
# Ollama reloads the model whenever the number changes, and one reload takes about half a minute.
CONTEXT_TOKENS = int(os.environ.get("CONTEXT_TOKENS", "16384"))

# Postgres with pgvector. The website uses a login that can only read.
# The second login owns the tables and is used by pipeline/load.py only.
DATABASE_URL = os.environ.get("DATABASE_URL", "")
INGEST_DATABASE_URL = os.environ.get("INGEST_DATABASE_URL", "")

# Switch for written answers. With 0 the search still works, but the model is not called.
MODEL_ENABLED = os.environ.get("MODEL_ENABLED", "1") == "1"

# Limits that protect the shared model server from a public page.
ASKS_PER_MINUTE = int(os.environ.get("ASKS_PER_MINUTE", "6"))        # per visitor
ANSWERS_PER_DAY = int(os.environ.get("ANSWERS_PER_DAY", "600"))      # all visitors together
MAX_WAITING = int(os.environ.get("MAX_WAITING", "4"))                # answers being written or waiting
