"""Provider Google Gemini (SDK ufficiale google-genai)."""

from typing import Generator, cast

from google.genai import types

from .base import BaseProvider

THINKING_START_TOKEN = "__FASTGPT_THINKING_START__"
THINKING_END_TOKEN = "__FASTGPT_THINKING_END__"


class GeminiProvider(BaseProvider):
    """Wrapper attorno a google.genai con supporto streaming e history."""

    def __init__(self, config) -> None:
        super().__init__(config)
        self._client = None   # lazy init
        self._model_name = None
        self.thinking_enabled: bool = False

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
        gemini_history: list[types.ContentDict] = [
            {
                "role": "user" if msg["role"] == "user" else "model",
                "parts": [{"text": msg["content"]}],
            }
            for msg in history
        ]

        assert self._model_name is not None

        chat_config = None
        if self.thinking_enabled:
            chat_config = types.GenerateContentConfig(
                thinking_config=types.ThinkingConfig(
                    include_thoughts=True,
                    thinking_budget=2048,
                )
            )

        chat = client.chats.create(  # type: ignore
            model=self._model_name,
            history=cast(list[types.ContentOrDict], gemini_history),
            config=chat_config,
        )
        response = chat.send_message_stream(message)

        thinking_started = False
        answer_started = False

        for chunk in response:
            try:
                candidates = getattr(chunk, "candidates", None) or []
                for candidate in candidates:
                    content = getattr(candidate, "content", None)
                    if content is None:
                        continue

                    parts = getattr(content, "parts", None) or []
                    for part in parts:
                        if getattr(part, "thought", False):
                            if not thinking_started and not answer_started:
                                thinking_started = True
                                yield THINKING_START_TOKEN
                            continue

                        text = getattr(part, "text", None)
                        if text:
                            if thinking_started and not answer_started:
                                answer_started = True
                                yield THINKING_END_TOKEN
                            yield text
            except (ValueError, AttributeError):
                # Alcuni chunk non contengono testo o hanno una forma diversa.
                pass

    @property
    def name(self) -> str:
        return "gemini"
