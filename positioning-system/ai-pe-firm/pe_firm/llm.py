"""Free LLM backends.

Providers
---------
- "ollama": a local model on your own computer (free, private). Default.
- "openai_compatible": any free-tier API that speaks the OpenAI chat format,
  e.g. Groq (https://api.groq.com/openai/v1) or Google Gemini
  (https://generativelanguage.googleapis.com/v1beta/openai). The key is read
  from the environment variable named in settings["llm"]["api_key_env"].
- "none": rules-only mode. Every agent still runs its math and checks; the
  narrative is written from templates instead of a model.

If the chosen provider can't be reached, the firm falls back to "none" and
says so in the memo, so a run never fails because the model is offline.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass

import requests


class LLMUnavailable(Exception):
    pass


@dataclass
class LLM:
    provider: str = "ollama"
    model: str = "llama3.1:8b"
    base_url: str = "http://localhost:11434"
    api_key_env: str = ""
    temperature: float = 0.2
    timeout_seconds: int = 180

    @classmethod
    def from_settings(cls, cfg: dict) -> "LLM":
        c = cfg.get("llm", {})
        return cls(
            provider=c.get("provider", "ollama"),
            model=c.get("model", "llama3.1:8b"),
            base_url=c.get("base_url", "http://localhost:11434").rstrip("/"),
            api_key_env=c.get("api_key_env", ""),
            temperature=float(c.get("temperature", 0.2)),
            timeout_seconds=int(c.get("timeout_seconds", 180)),
        )

    # ------------------------------------------------------------------ #
    def available(self) -> tuple[bool, str]:
        """Cheap check so the pipeline can decide once, up front."""
        if self.provider == "none":
            return False, "Rules-only mode (no AI model selected)."
        try:
            if self.provider == "ollama":
                r = requests.get(f"{self.base_url}/api/tags", timeout=5)
                r.raise_for_status()
                names = [m.get("name", "") for m in r.json().get("models", [])]
                if not any(n == self.model or n.split(":")[0] == self.model.split(":")[0] for n in names):
                    return False, (f"Ollama is running but the model '{self.model}' isn't pulled. "
                                   f"Run: ollama pull {self.model}")
                return True, f"Ollama · {self.model}"
            if self.provider == "openai_compatible":
                if not self._key():
                    return False, f"No API key found in the environment variable '{self.api_key_env}'."
                return True, f"{self.base_url} · {self.model}"
        except requests.RequestException as e:
            return False, f"Couldn't reach the AI model ({self.provider}): {e.__class__.__name__}."
        return False, f"Unknown provider '{self.provider}'."

    def _key(self) -> str:
        return os.environ.get(self.api_key_env, "") if self.api_key_env else ""

    # ------------------------------------------------------------------ #
    def chat(self, system: str, user: str) -> str:
        try:
            if self.provider == "ollama":
                r = requests.post(
                    f"{self.base_url}/api/chat",
                    json={
                        "model": self.model,
                        "stream": False,
                        "options": {"temperature": self.temperature},
                        "messages": [
                            {"role": "system", "content": system},
                            {"role": "user", "content": user},
                        ],
                    },
                    timeout=self.timeout_seconds,
                )
                r.raise_for_status()
                return r.json()["message"]["content"].strip()
            if self.provider == "openai_compatible":
                r = requests.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self._key()}"},
                    json={
                        "model": self.model,
                        "temperature": self.temperature,
                        "messages": [
                            {"role": "system", "content": system},
                            {"role": "user", "content": user},
                        ],
                    },
                    timeout=self.timeout_seconds,
                )
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"].strip()
        except (requests.RequestException, KeyError, ValueError, json.JSONDecodeError) as e:
            raise LLMUnavailable(str(e)) from e
        raise LLMUnavailable(f"Unknown provider '{self.provider}'")
