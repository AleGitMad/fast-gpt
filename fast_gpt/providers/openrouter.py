"""Provider OpenRouter — usa l'SDK openai con base_url override."""

from typing import Generator
from .base import BaseProvider


class OpenRouterProvider(BaseProvider):
    """Accede a OpenRouter tramite l'interfaccia compatibile OpenAI."""

    _BASE_URL = "https://openrouter.ai/api/v1"

    def __init__(self, config) -> None:
        super().__init__(config)
        self._client = None  # lazy init

    # ------------------------------------------------------------------
    # Lazy initialization
    # ------------------------------------------------------------------

    def _get_client(self):
        if self._client is not None:
            return self._client

        try:
            from openai import OpenAI
        except ImportError as exc:
            raise ImportError(
                "openai non installato.\n"
                "Esegui: pip install openai"
            ) from exc

        cfg = self.config.get_provider_config("openrouter")
        api_key = cfg.get("api_key", "")

        if not api_key:
            raise ValueError(
                "API key OpenRouter mancante.\n"
                "Imposta OPENROUTER_API_KEY nel file .env oppure in "
                "~/.config/fast-gpt/config.json"
            )

        self._client = OpenAI(
            base_url=self._BASE_URL,
            api_key=api_key,
            default_headers={
                "HTTP-Referer": cfg.get("site_url", ""),
                "X-Title": cfg.get("site_name", "fast-gpt"),
            },
        )
        return self._client

    # ------------------------------------------------------------------
    # BaseProvider
    # ------------------------------------------------------------------

    def stream(
        self,
        message: str,
        history: list[dict[str, str]],
    ) -> Generator[str, None, None]:
        client = self._get_client()
        cfg = self.config.get_provider_config("openrouter")
        model = cfg.get("model", "openai/gpt-4o-mini")

        # History + nuovo messaggio utente
        messages = [
            {"role": msg["role"], "content": msg["content"]}
            for msg in history
        ]
        messages.append({"role": "user", "content": message})

        completion = client.chat.completions.create(
            model=model,
            messages=messages,
            stream=True,
        )

        for chunk in completion:
            try:
                delta = chunk.choices[0].delta
                if delta.content:
                    yield delta.content
            except (IndexError, AttributeError):
                pass

    @property
    def name(self) -> str:
        return "openrouter"
