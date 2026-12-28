import time
import requests
from fastapi import HTTPException

from app.config import cfg


def ollama_url(path: str) -> str:
    """Build a full Ollama endpoint URL from a relative API path."""
    return cfg.ollama_base_url.rstrip("/") + path


def list_pulled_models() -> list[dict]:
    """Return locally pulled Ollama models with size, quantization, and modified timestamp."""
    try:
        r = requests.get(ollama_url("/api/tags"), timeout=3)
        r.raise_for_status()
        models = []
        for m in r.json().get("models") or []:
            details = m.get("details") or {}
            models.append(
                {
                    "name": m.get("name"),
                    "size_mb": round((m.get("size") or 0) / (1024 * 1024), 1),
                    "parameter_size": details.get("parameter_size"),
                    "quantization": details.get("quantization_level"),
                    "family": details.get("family"),
                    "modified_at": m.get("modified_at"),
                }
            )
        return models
    except requests.RequestException:
        return []


def ollama_chat(messages: list[dict], stream: bool = False):
    """Send a chat completion request to Ollama, optionally returning the streaming response."""
    try:
        r = requests.post(
            ollama_url("/api/chat"),
            json={"model": cfg.ollama_chat_model, "messages": messages, "stream": stream},
            stream=stream,
            timeout=(10, 600),
        )
        r.raise_for_status()
        return r if stream else r.json()["message"]["content"]
    except requests.RequestException as e:
        raise HTTPException(503, f"Ollama chat error: {e}")


def ollama_chat_with_meta(messages: list[dict], model: str | None = None) -> tuple[str, dict]:
    """Send a non-streaming chat request and return (content, token_and_timing_meta)."""
    target_model = (model or cfg.ollama_chat_model).strip()
    started = time.perf_counter()
    try:
        r = requests.post(
            ollama_url("/api/chat"),
            json={"model": target_model, "messages": messages, "stream": False},
            timeout=(10, 600),
        )
        r.raise_for_status()
        data = r.json()
    except requests.RequestException as e:
        raise HTTPException(503, f"Ollama chat error: {e}")

    gen_ms = int((time.perf_counter() - started) * 1000)
    prompt_tokens = int(data.get("prompt_eval_count") or 0)
    completion_tokens = int(data.get("eval_count") or 0)
    eval_ns = int(data.get("eval_duration") or 0)
    tok_per_sec = round(completion_tokens / (eval_ns / 1e9), 1) if eval_ns > 0 and completion_tokens > 0 else None
    load_ms = round(int(data.get("load_duration") or 0) / 1e6, 1)

    return data["message"]["content"], {
        "model": data.get("model") or target_model,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "tokens_per_sec": tok_per_sec,
        "generation_ms": gen_ms,
        "load_ms": load_ms,
    }


def embed_batch_with_meta(texts: list[str], batch_size: int = 16) -> tuple[list[list[float]], dict]:
    """Generate embeddings in batches and return (vectors, timing_and_token_meta)."""
    if not texts:
        return [], {"model": cfg.ollama_embed_model, "embed_ms": 0, "embed_tokens": 0}

    started = time.perf_counter()
    all_vectors: list[list[float]] = []
    total_tokens = 0
    used_model = cfg.ollama_embed_model

    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        try:
            r = requests.post(
                ollama_url("/api/embed"),
                json={"model": cfg.ollama_embed_model, "input": batch},
                timeout=180,
            )
            r.raise_for_status()
            data = r.json()
            used_model = data.get("model") or used_model
            vectors = data.get("embeddings") or []
            if len(vectors) != len(batch):
                raise HTTPException(503, "Unexpected embedding count returned from Ollama.")
            all_vectors.extend(vectors)
            if data.get("prompt_eval_count") is not None:
                total_tokens += int(data["prompt_eval_count"])
            else:
                total_tokens += sum(max(1, len(t) // 4) for t in batch)
        except requests.RequestException as e:
            raise HTTPException(503, f"Ollama embedding error: {e}")

    return all_vectors, {
        "model": used_model,
        "embed_ms": int((time.perf_counter() - started) * 1000),
        "embed_tokens": total_tokens,
    }


def embed_batch(texts: list[str], batch_size: int = 16) -> list[list[float]]:
    """Generate dense embedding vectors in batches via Ollama's /api/embed endpoint."""
    vectors, _ = embed_batch_with_meta(texts, batch_size=batch_size)
    return vectors


def embed(text: str) -> list[float]:
    """Generate a single dense embedding vector for the given text via Ollama."""
    vectors = embed_batch([text], batch_size=1)
    if not vectors:
        raise HTTPException(503, "No embedding returned. Run ollama pull nomic-embed-text.")
    return vectors[0]
