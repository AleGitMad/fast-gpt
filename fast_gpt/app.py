"""Gtk.Application — gestisce istanza singola via DBus."""

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gio # type: ignore


class FastGPTApp(Gtk.Application):
    """Single-instance application.  Alla seconda invocazione mostra la finestra esistente."""

    APP_ID = "com.fastgpt.app"

    def __init__(self) -> None:
        super().__init__(
            application_id=self.APP_ID,
            flags=Gio.ApplicationFlags.FLAGS_NONE,
        )
        self._window = None

    # ------------------------------------------------------------------
    # Gtk.Application overrides
    # ------------------------------------------------------------------

    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)

        # Keep the process alive even when all windows are hidden
        self.hold()

        # Prefer dark theme (GTK honours the user's system theme too)
        settings = Gtk.Settings.get_default()
        if settings:
            settings.set_property("gtk-application-prefer-dark-theme", True)

    def do_activate(self) -> None:
        """Called on first launch AND on every subsequent invocation."""
        if self._window is None:
            # Import here to keep startup fast
            from .window import FastGPTWindow
            self._window = FastGPTWindow(application=self)

        self._window.present()
        self._window.focus_entry()
