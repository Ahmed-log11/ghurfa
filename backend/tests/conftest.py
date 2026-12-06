"""
conftest.py

Owner: Ahmed
Purpose: Shared pytest setup for every test in backend/tests. pytest loads this file by itself.

Tests never call a real LLM or paid API. Before each test:
- the API keys are removed from the environment, so get_llm() / stylist_llm() return None and
  the rule-based paths run (fast, free, the same result every time);
- python-dotenv's load_dotenv() does nothing, so the project's .env can't put a key back in the
  middle of a test (graph.stylist_llm and stylist_agent call it at run time).

A test that needs a key sets a fake one itself with monkeypatch.setenv (it runs after this).
"""

from __future__ import annotations

import pytest

API_KEYS = ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "FAL_KEY")


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch):
    for key in API_KEYS:
        monkeypatch.delenv(key, raising=False)
    try:
        import dotenv
    except ImportError:
        return
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
