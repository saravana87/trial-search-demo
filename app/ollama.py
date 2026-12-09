"""Client for the model server (Ollama). This is the only file that talks to a model.

Two models are used: one turns text into numbers for search (embed), the other
writes the answer (stream). There is no fallback and no canned answer here. If
the server does not answer, Unavailable is raised and the caller says so.
"""
import json
import time

import httpx


class Unavailable(Exception):
    """The model server did not give a usable answer. The message never contains the URL or key."""


class Ollama:
    def __init__(self, url, api_key="", chat_model="", embed_model="", timeout_s=120.0, context_tokens=None):
        self.url = url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self.chat_model = chat_model
        self.embed_model = embed_model
        self.context_tokens = context_tokens              # None leaves it to the server's own setting
        self.timeout = httpx.Timeout(timeout_s, connect=10)

    def embed(self, texts):
        """One list of numbers per text."""
        payload = {"model": self.embed_model, "input": texts}
        try:
            response = httpx.post(f"{self.url}/api/embed", json=payload, headers=self.headers, timeout=self.timeout)
        except httpx.HTTPError as problem:
            raise Unavailable(f"no connection to the model server ({type(problem).__name__})") from problem
        if response.status_code != 200:
            raise Unavailable(f"the model server answered with HTTP {response.status_code}")
        vectors = response.json().get("embeddings") or []
        if len(vectors) != len(texts):
            raise Unavailable("the model server sent an answer that could not be read")
        return vectors

    def stream(self, messages, max_tokens=350):
        """The answer, piece by piece as the model writes it. The last item is a dict with the counts."""
        payload = {
            "model": self.chat_model,
            "messages": messages,
            "stream": True,
            "think": False,                               # Gemma 4 would otherwise reason first, slowly
            "options": {"temperature": 0, "num_predict": max_tokens},
        }
        if self.context_tokens:
            payload["options"]["num_ctx"] = self.context_tokens
        started = time.monotonic()
        first_piece_at = None
        try:
            with httpx.stream("POST", f"{self.url}/api/chat", json=payload, headers=self.headers,
                              timeout=self.timeout) as response:
                if response.status_code != 200:
                    raise Unavailable(f"the model server answered with HTTP {response.status_code}")
                for line in response.iter_lines():
                    if not line:
                        continue
                    part = json.loads(line)
                    piece = part.get("message", {}).get("content", "")
                    if piece:
                        first_piece_at = first_piece_at or time.monotonic()
                        yield piece
                    if part.get("done"):
                        yield {
                            "model": self.chat_model,
                            "prompt_tokens": part.get("prompt_eval_count", 0),
                            "output_tokens": part.get("eval_count", 0),
                            "seconds": round(time.monotonic() - started, 2),
                            "seconds_to_first_word": round((first_piece_at or time.monotonic()) - started, 2),
                        }
                        return
        except httpx.HTTPError as problem:
            raise Unavailable(f"no connection to the model server ({type(problem).__name__})") from problem
        except ValueError as problem:
            raise Unavailable("the model server sent an answer that could not be read") from problem
        raise Unavailable("the model server stopped before the answer was finished")

    def reachable(self):
        """Cheap check that the model server answers. Used by the status endpoint."""
        try:
            return httpx.get(f"{self.url}/api/version", headers=self.headers, timeout=5).status_code == 200
        except httpx.HTTPError:
            return False

    # The server takes a model out of memory after some minutes without use. Loading the chat model
    # again takes about half a minute, and the next visitor would wait for it. The two calls below
    # let the website load it early and tell the visitor when it is still loading.

    def wake(self):
        """Load both models into memory without writing anything. A chat with no messages does only that."""
        options = {"num_ctx": self.context_tokens} if self.context_tokens else {}
        try:
            httpx.post(f"{self.url}/api/embed", json={"model": self.embed_model, "input": ["wake"]},
                       headers=self.headers, timeout=self.timeout)
            httpx.post(f"{self.url}/api/chat", json={"model": self.chat_model, "messages": [], "options": options},
                       headers=self.headers, timeout=self.timeout)
        except httpx.HTTPError as problem:
            raise Unavailable(f"no connection to the model server ({type(problem).__name__})") from problem

    def loaded(self):
        """True when the chat model is in memory, False when it is not, None when the server does not say."""
        try:
            response = httpx.get(f"{self.url}/api/ps", headers=self.headers, timeout=3)
            names = [model.get("name") for model in response.json()["models"]]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return None
        return self.chat_model in names if response.status_code == 200 else None
