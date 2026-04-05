"""Provider Google Gemini (SDK ufficiale google-genai)."""

from typing import Generator
from .base import BaseProvider


class GeminiProvider(BaseProvider):
    """Wrapper attorno a google.genai con supporto streaming e history."""

    def __init__(self, config) -> None:
        super().__init__(config)
        self._client = None   # lazy init
        self._model_name = None

    # ------------------------------------------------------------------
    # Lazy initialization
    # ------------------------------------------------------------------

    def _get_client(self):
        if self._client is not None:
            return self._client

        try:
            from google import genai
        except ImportError as exc:
            raise ImportError(
                "google-genai non installato.\n"
                "Esegui: pip install google-genai"
            ) from exc

        cfg = self.config.get_provider_config("gemini")
        api_key = cfg.get("api_key", "")
        self._model_name = cfg.get("model", "gemini-2.0-flash")

        if not api_key:
            raise ValueError(
                "API key Gemini mancante.\n"
                "Imposta GEMINI_API_KEY nel file .env oppure in "
                "~/.config/fast-gpt/config.json"
            )

        self._client = genai.Client(api_key=api_key)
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

        # Converti history nel formato Gemini: {"role": "user"|"model", "parts": [{"text": ...}]}
        gemini_history = [
            {
                "role": "user" if msg["role"] == "user" else "model",
                "parts": [{"text": msg["content"]}],
            }
            for msg in history
        ]

        chat = client.chats.create(model=self._model_name, history=gemini_history) # type: ignore
        response = chat.send_message_stream(message)

        for chunk in response:
            try:
                text = chunk.text
                if text:
                    yield text
            except (ValueError, AttributeError):
                # Alcuni chunk non contengono testo (safety ratings, ecc.)
                pass

    @property
    def name(self) -> str:
        return "gemini"
