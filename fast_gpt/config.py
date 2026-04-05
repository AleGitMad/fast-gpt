"""Gestione configurazione: ~/.config/fast-gpt/config.json + .env."""

import json
import os
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Percorsi
# ---------------------------------------------------------------------------

CONFIG_DIR  = Path.home() / ".config" / "fast-gpt"
CONFIG_FILE = CONFIG_DIR / "config.json"

# Cerca .env nella directory del progetto (padre di questo file)
_PROJECT_ROOT = Path(__file__).parent.parent

# ---------------------------------------------------------------------------
# Modelli disponibili
# ---------------------------------------------------------------------------

GEMINI_MODELS: list[str] = [
    "gemini-flash-latest",
    "gemini-2.0-flash",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.5-pro-exp-03-25",
    "gemini-1.5-pro",
    "gemini-1.5-flash"
]

OPENROUTER_MODELS: list[str] = [
    "openai/gpt-4o-mini",
    "openai/gpt-4o",
    "anthropic/claude-3.5-haiku",
    "anthropic/claude-sonnet-4-5",
    "meta-llama/llama-3.3-70b-instruct",
    "google/gemini-flash-1.5",
    "mistralai/mistral-nemo",
]

# ---------------------------------------------------------------------------
# Valori predefiniti
# ---------------------------------------------------------------------------

_DEFAULTS: dict[str, Any] = {
    "provider": "gemini",
    "gemini": {
        "api_key": "",
        "model": "gemini-2.5-flash",
    },
    "openrouter": {
        "api_key": "",
        "model": "openai/gpt-4o-mini",
        "site_url": "https://github.com/fast-gpt",
        "site_name": "fast-gpt",
    },
}


# ---------------------------------------------------------------------------
# Classe Config
# ---------------------------------------------------------------------------

class Config:
    def __init__(self) -> None:
        self._load_dotenv()
        self._data = self._load()

    # ------------------------------------------------------------------
    # Caricamento
    # ------------------------------------------------------------------

    def _load_dotenv(self) -> None:
        """Parsing minimale di .env senza dipendenze esterne."""
        for candidate in [Path(".env"), _PROJECT_ROOT / ".env"]:
            if candidate.exists():
                try:
                    with open(candidate) as fh:
                        for line in fh:
                            line = line.strip()
                            if not line or line.startswith("#") or "=" not in line:
                                continue
                            key, _, val = line.partition("=")
                            # Rimuove virgolette opzionali
                            val = val.strip().strip('"').strip("'")
                            os.environ.setdefault(key.strip(), val)
                except OSError:
                    pass
                break

    def _load(self) -> dict[str, Any]:
        data = _deep_merge({}, _DEFAULTS)

        # Dal file JSON
        if CONFIG_FILE.exists():
            try:
                with open(CONFIG_FILE) as fh:
                    saved = json.load(fh)
                data = _deep_merge(data, saved)
            except (OSError, json.JSONDecodeError):
                pass

        # Sovrascritture da env
        for provider in ("gemini", "openrouter"):
            env_key = os.environ.get(f"{provider.upper()}_API_KEY", "")
            if env_key:
                data[provider]["api_key"] = env_key

        env_provider = os.environ.get("FAST_GPT_PROVIDER", "")
        if env_provider:
            data["provider"] = env_provider

        return data

    # ------------------------------------------------------------------
    # Persistenza
    # ------------------------------------------------------------------

    def save(self) -> None:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_FILE, "w") as fh:
            json.dump(self._data, fh, indent=2)

    # ------------------------------------------------------------------
    # Accessori
    # ------------------------------------------------------------------

    @property
    def provider(self) -> str:
        return self._data.get("provider", "gemini")

    def set_provider(self, name: str) -> None:
        self._data["provider"] = name
        self.save()

    def get_provider_config(self, name: str | None = None) -> dict[str, Any]:
        name = name or self.provider
        return self._data.get(name, {})

    def get_api_key(self, provider: str | None = None) -> str:
        provider = provider or self.provider
        return self._data.get(provider, {}).get("api_key", "")

    def get_model(self, provider: str | None = None) -> str:
        provider = provider or self.provider
        return self._data.get(provider, {}).get("model", "")

    def set_model(self, provider: str, model: str) -> None:
        self._data.setdefault(provider, {})["model"] = model
        self.save()

    def set_api_key(self, provider: str, key: str) -> None:
        self._data.setdefault(provider, {})["api_key"] = key
        self.save()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _deep_merge(base: dict, override: dict) -> dict:
    result = dict(base)
    for key, val in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(val, dict):
            result[key] = _deep_merge(result[key], val)
        else:
            result[key] = val
    return result
