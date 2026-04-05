"""Interfaccia astratta per i provider AI."""

from abc import ABC, abstractmethod
from typing import Generator


class BaseProvider(ABC):
    def __init__(self, config) -> None:
        self.config = config

    @abstractmethod
    def stream(
        self,
        message: str,
        history: list[dict[str, str]],
    ) -> Generator[str, None, None]:
        """Genera token uno alla volta.

        Args:
            message: messaggio corrente dell'utente.
            history: lista di dict {"role": "user"|"assistant", "content": str}
                     che rappresenta i turni precedenti.

        Yields:
            Frammenti di testo (token) man mano che arrivano dall'API.
        """

    @property
    @abstractmethod
    def name(self) -> str:
        """Nome leggibile del provider."""
