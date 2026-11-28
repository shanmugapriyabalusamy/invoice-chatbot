"""Minimal client for any OpenAI-compatible chat-completions endpoint (OpenAI, Groq, OpenRouter, Ollama...)."""
import requests
from flask import current_app


def configured():
    return bool(current_app.config.get("LLM_ENABLED"))


def chat(messages, temperature=0.1, max_tokens=700):
    cfg = current_app.config
    headers = {"Content-Type": "application/json"}
    if cfg["LLM_API_KEY"]:
        headers["Authorization"] = f"Bearer {cfg['LLM_API_KEY']}"
    r = requests.post(f"{cfg['LLM_BASE_URL']}/chat/completions", headers=headers, timeout=60,
                      json={"model": cfg["LLM_MODEL"], "messages": messages,
                            "temperature": temperature, "max_tokens": max_tokens})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()
