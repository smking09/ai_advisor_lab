"""Shared pytest configuration & optional stubs for offline regression tests."""

from __future__ import annotations

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def ensure_optional_stubs() -> None:
    """Install lightweight stubs only for packages absent from the test environment."""
    if "pypdf" not in sys.modules:
        try:
            import pypdf  # noqa: F401
        except ImportError:
            mod = types.ModuleType("pypdf")
            mod.PdfReader = object
            sys.modules["pypdf"] = mod

    if "requests" not in sys.modules:
        try:
            import requests  # noqa: F401
        except ImportError:
            mod = types.ModuleType("requests")
            mod.RequestException = Exception
            mod.post = None
            mod.get = None
            sys.modules["requests"] = mod

    if "fastapi" not in sys.modules:
        try:
            import fastapi  # noqa: F401
        except ImportError:
            mod = types.ModuleType("fastapi")
            mod.Header = lambda *a, **k: None
            mod.HTTPException = Exception
            sys.modules["fastapi"] = mod

    if "psycopg_pool" not in sys.modules:
        try:
            import psycopg_pool  # noqa: F401
        except ImportError:
            mod = types.ModuleType("psycopg_pool")
            mod.ConnectionPool = lambda *a, **k: types.SimpleNamespace(closed=True)
            sys.modules["psycopg_pool"] = mod

    if "pydantic_settings" not in sys.modules:
        try:
            import pydantic_settings  # noqa: F401
        except ImportError:
            mod = types.ModuleType("pydantic_settings")

            class _FakeSettings:
                def __init__(self) -> None:
                    self.database_url = "postgresql://test:test@localhost:5432/test"
                    self.ollama_base_url = "http://localhost:11434"
                    self.ollama_chat_model = "qwen2.5:3b"
                    self.ollama_embed_model = "nomic-embed-text"
                    self.openai_api_key = None
                    self.openai_model = "gpt-4o-mini"
                    self.embed_dim = 768
                    self.top_k = 4
                    self.max_upload_mb = 15

            mod.BaseSettings = _FakeSettings
            mod.SettingsConfigDict = dict
            sys.modules["pydantic_settings"] = mod


ensure_optional_stubs()
