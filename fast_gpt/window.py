"""Finestra di chat principale (GTK 4, tema scuro, no decorazioni)."""

import re
import threading
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib, Pango # type: ignore

from .config import Config, GEMINI_MODELS, OPENROUTER_MODELS
from .providers.base import BaseProvider
from .providers import get_provider
from .providers.gemini import THINKING_END_TOKEN, THINKING_START_TOKEN

# ---------------------------------------------------------------------------
# Percorso CSS
# ---------------------------------------------------------------------------

_CSS_PATH = Path(__file__).parent.parent / "style.css"

# CSS minimale di emergenza se style.css non è trovato
_FALLBACK_CSS = """
window#main-window { background: transparent; }
#root { background-color: #262624; border-radius: 18px;
        border: 1px solid rgba(255,247,235,0.07); color: #e8e2d8; }
#header { background-color: #222220; padding: 12px 20px; border-radius: 18px 18px 0 0; }
#chat-view text { background-color: #262624; color: #e8e2d8; }
#input-card { background-color: #222220; padding: 16px 20px; border-radius: 0 0 18px 18px; }
#prompt-textarea { background-color: rgba(255,247,235,0.04); color: #e8e2d8;
                   border: 1px solid rgba(255,247,235,0.09); border-radius: 13px; }
#run-btn { background-color: rgba(201,169,122,0.14); color: #c9a97a;
           border: 1px solid rgba(201,169,122,0.28); border-radius: 9px; }
"""


# ---------------------------------------------------------------------------
# Finestra
# ---------------------------------------------------------------------------

class FastGPTWindow(Gtk.ApplicationWindow):
    """Finestra principale: headerbar custom, TextView, Entry."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)

        self.config = Config()
        self.provider: BaseProvider | None = None
        self.history: list[dict[str, str]] = []  # turni di conversazione

        # Stato streaming
        self._is_streaming = False
        self._scroll_pending = False
        self._auto_scroll = True          # False se l'utente ha preso il controllo
        self._scroll_programmatic = False # True durante uno scroll automatico
        self._ai_response_start: "Gtk.TextMark | None" = None
        self._thinking_start_mark: "Gtk.TextMark | None" = None
        self._thinking_end_mark: "Gtk.TextMark | None" = None
        self._accumulated_ai_text: str = ""  # testo accumulato per markdown incrementale

        # Animazione di caricamento (in attesa del primo token)
        self._loading_timer_id: int | None = None
        self._loading_start_mark: "Gtk.TextMark | None" = None
        self._loading_frame: int = 0

        self._load_css()
        self._setup_window()
        self._setup_ui()
        self._setup_keybindings()
        self._refresh_provider()

    # ------------------------------------------------------------------
    # CSS
    # ------------------------------------------------------------------

    def _load_css(self) -> None:
        provider = Gtk.CssProvider()
        try:
            if _CSS_PATH.exists():
                provider.load_from_path(str(_CSS_PATH))
            else:
                provider.load_from_string(_FALLBACK_CSS)
        except Exception as exc:
            print(f"[fast-gpt] CSS warning: {exc}")
            try:
                provider.load_from_string(_FALLBACK_CSS)
            except Exception:
                pass

        display = Gdk.Display.get_default()
        Gtk.StyleContext.add_provider_for_display(
            display,
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    # ------------------------------------------------------------------
    # Proprietà finestra
    # ------------------------------------------------------------------

    def _setup_window(self) -> None:
        self.set_name("main-window")
        self.set_title("fast-gpt")
        self.set_default_size(960, 720)
        self.set_decorated(False)       # Nessuna barra del titolo di sistema
        self.set_resizable(True)
        self.set_hide_on_close(True)    # ESC/chiudi → hide, non quit
        self.connect("show", lambda _w: GLib.idle_add(self._center_on_screen))

    # ------------------------------------------------------------------
    # Layout UI
    # ------------------------------------------------------------------

    def _setup_ui(self) -> None:
        # ── Contenitore radice ────────────────────────────────────────
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.set_name("root")
        self.set_child(root)

        # ── Header (drag area) ────────────────────────────────────────
        handle = Gtk.WindowHandle()
        handle.set_name("header-handle")
        root.append(handle)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        header.set_name("header")
        handle.set_child(header)

        title_lbl = Gtk.Label(label="⚡ fast-gpt")
        title_lbl.set_name("app-title")
        title_lbl.set_hexpand(True)
        title_lbl.set_xalign(0.0)
        header.append(title_lbl)

        # Selettore provider
        prov_lbl = Gtk.Label(label="Provider")
        prov_lbl.set_name("selector-label")
        header.append(prov_lbl)

        self._provider_dd = Gtk.DropDown()
        self._provider_dd.set_name("provider-dropdown")
        prov_strings = Gtk.StringList()
        for p in ("gemini", "openrouter"):
            prov_strings.append(p)
        self._provider_dd.set_model(prov_strings)
        current_prov = self.config.provider
        self._provider_dd.set_selected(0 if current_prov == "gemini" else 1)
        self._provider_dd.connect("notify::selected", self._on_provider_changed)
        header.append(self._provider_dd)

        # Selettore modello
        mod_lbl = Gtk.Label(label="Model")
        mod_lbl.set_name("selector-label")
        header.append(mod_lbl)

        self._model_dd = Gtk.DropDown()
        self._model_dd.set_name("model-dropdown")
        self._rebuild_model_dropdown(current_prov, connect=False)
        self._model_dd.connect("notify::selected", self._on_model_changed)
        header.append(self._model_dd)

        # Thinking mode (solo Gemini)
        self._thinking_sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        self._thinking_sep.set_margin_start(8)
        self._thinking_sep.set_margin_end(4)
        header.append(self._thinking_sep)

        self._thinking_lbl = Gtk.Label(label="Thinking")
        self._thinking_lbl.set_name("selector-label")
        header.append(self._thinking_lbl)

        self._thinking_switch = Gtk.Switch()
        self._thinking_switch.set_name("thinking-switch")
        self._thinking_switch.set_active(False)
        self._thinking_switch.set_valign(Gtk.Align.CENTER)
        self._thinking_switch.connect("notify::active", self._on_thinking_toggled)
        header.append(self._thinking_switch)

        self._update_thinking_visibility()

        # Pulsante chiudi (nasconde)
        close_btn = Gtk.Button(label="✕")
        close_btn.set_name("close-btn")
        close_btn.set_tooltip_text("Nascondi (Esc)")
        close_btn.connect("clicked", lambda _w: self.hide())
        header.append(close_btn)

        # ── Area chat ─────────────────────────────────────────────────
        self._scroll = Gtk.ScrolledWindow()
        self._scroll.set_name("chat-scroll")
        self._scroll.set_vexpand(True)
        self._scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        root.append(self._scroll)
        # Rileva scroll manuale dell'utente
        self._scroll.get_vadjustment().connect("value-changed", self._on_scroll_value_changed)

        self._tv = Gtk.TextView()
        self._tv.set_name("chat-view")
        self._tv.set_editable(False)
        self._tv.set_cursor_visible(False)
        self._tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._tv.set_left_margin(16)
        self._tv.set_right_margin(16)
        self._tv.set_top_margin(14)
        self._tv.set_bottom_margin(14)
        self._tv.set_pixels_above_lines(1)
        self._tv.set_pixels_below_lines(1)
        self._scroll.set_child(self._tv)

        self._buf = self._tv.get_buffer()
        self._setup_text_tags()

        # Marca permanente di fine buffer per lo scroll
        end_iter = self._buf.get_end_iter()
        self._end_mark = self._buf.create_mark("end", end_iter, left_gravity=False)

        # ── Input card ────────────────────────────────────────────────
        input_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        input_card.set_name("input-card")
        root.append(input_card)

        # Overlay per mostrare il placeholder sopra la textarea
        input_overlay = Gtk.Overlay()
        input_overlay.set_name("input-overlay")
        input_card.append(input_overlay)

        input_scroll = Gtk.ScrolledWindow()
        input_scroll.set_name("input-scroll")
        input_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        input_scroll.set_min_content_height(60)
        input_scroll.set_max_content_height(140)
        input_scroll.set_propagate_natural_height(False)

        self._input_tv = Gtk.TextView()
        self._input_tv.set_name("prompt-textarea")
        self._input_tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._input_tv.set_left_margin(18)
        self._input_tv.set_right_margin(18)
        self._input_tv.set_top_margin(12)
        self._input_tv.set_bottom_margin(12)
        self._input_tv.set_pixels_above_lines(0)
        self._input_tv.set_pixels_below_lines(0)
        input_scroll.set_child(self._input_tv)
        input_overlay.set_child(input_scroll)

        self._placeholder_lbl = Gtk.Label(
            label="Scrivi un messaggio…  (Enter = invia  |  Shift+Enter = a capo  |  Esc = nascondi)"
        )
        self._placeholder_lbl.set_name("prompt-placeholder")
        self._placeholder_lbl.set_xalign(0.0)
        self._placeholder_lbl.set_valign(Gtk.Align.START)
        self._placeholder_lbl.set_margin_start(18)
        self._placeholder_lbl.set_margin_top(12)
        input_overlay.add_overlay(self._placeholder_lbl)
        self._placeholder_lbl.set_can_target(False)

        self._input_buf = self._input_tv.get_buffer()
        self._input_buf.connect("changed", self._on_input_changed)

        input_key_ctrl = Gtk.EventControllerKey()
        input_key_ctrl.connect("key-pressed", self._on_input_key_pressed)
        self._input_tv.add_controller(input_key_ctrl)

        # ── Toolbar inferiore ─────────────────────────────────────────
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        toolbar.set_name("input-toolbar")
        input_card.append(toolbar)

        clear_btn = Gtk.Button(label="⌫")
        clear_btn.set_name("toolbar-btn")
        clear_btn.set_tooltip_text("Cancella conversazione")
        clear_btn.connect("clicked", self._on_clear)
        toolbar.append(clear_btn)

        new_chat_btn = Gtk.Button(label="＋ Nuova chat")
        new_chat_btn.set_name("toolbar-btn")
        new_chat_btn.set_tooltip_text("Inizia una nuova conversazione (la chat corrente viene persa)")
        new_chat_btn.connect("clicked", self._on_new_chat)
        toolbar.append(new_chat_btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        toolbar.append(spacer)

        self._send_btn = Gtk.Button()
        self._send_btn.set_name("run-btn")
        run_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        run_box.set_halign(Gtk.Align.CENTER)
        run_label = Gtk.Label(label="Run")
        run_arrow = Gtk.Label(label="↵")
        run_box.append(run_label)
        run_box.append(run_arrow)
        self._send_btn.set_child(run_box)
        self._send_btn.set_tooltip_text("Invia (Enter)")
        self._send_btn.connect("clicked", self._on_send)
        toolbar.append(self._send_btn)

    # ------------------------------------------------------------------
    # Tag testo (colori chat)
    # ------------------------------------------------------------------

    def _setup_text_tags(self) -> None:
        buf = self._buf

        # Label "Utente:"
        buf.create_tag(
            "user-label",
            foreground="#a09488",       # warm greige
            weight=Pango.Weight.SEMIBOLD,
        )
        # Testo utente
        buf.create_tag("user-text", foreground="#e8e2d8")

        # Label "AI:"
        buf.create_tag(
            "ai-label",
            foreground="#98a888",       # muted sage
            weight=Pango.Weight.SEMIBOLD,
        )
        # Testo AI
        buf.create_tag("ai-text", foreground="#e8e2d8")

        # Errori
        buf.create_tag(
            "error-label",
            foreground="#c97a5a",       # terracotta
            weight=Pango.Weight.SEMIBOLD,
        )
        buf.create_tag("error-text", foreground="#c97a5a")

        # Testo di sistema / avviso
        buf.create_tag(
            "system-text",
            foreground="#6b6358",       # warm dim
            style=Pango.Style.ITALIC,
        )

        # ── Tag Markdown ──────────────────────────────────────────────
        buf.create_tag("md-bold", weight=Pango.Weight.BOLD)
        buf.create_tag("md-italic", style=Pango.Style.ITALIC)
        buf.create_tag(
            "md-code",
            family="monospace",
            foreground="#c9a97a",       # warm sand-gold accent
            background="#1f1e1c",
        )
        buf.create_tag(
            "md-code-block",
            family="monospace",
            foreground="#c8c0b4",       # warm off-white for code
            background="#1f1e1c",
            left_margin=28,
            paragraph_background="#1f1e1c",
        )
        buf.create_tag(
            "md-h1",
            weight=Pango.Weight.BOLD,
            scale=1.35,
            foreground="#d4c4aa",       # warm tan
        )
        buf.create_tag(
            "md-h2",
            weight=Pango.Weight.BOLD,
            scale=1.18,
            foreground="#d4c4aa",
        )
        buf.create_tag(
            "md-h3",
            weight=Pango.Weight.BOLD,
            scale=1.05,
            foreground="#d4c4aa",
        )
        buf.create_tag(
            "md-list-bullet",
            foreground="#c9a97a",       # accent sand-gold
            weight=Pango.Weight.BOLD,
        )
        buf.create_tag(
            "md-code-lang",
            family="monospace",
            foreground="#6b6358",       # warm dim
            size_points=11,
        )

    # ------------------------------------------------------------------
    # Tastiera
    # ------------------------------------------------------------------

    def _setup_keybindings(self) -> None:
        ctrl = Gtk.EventControllerKey()
        ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(ctrl)

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.hide()
            return True
        ctrl_held = bool(state & Gdk.ModifierType.CONTROL_MASK)
        if ctrl_held and keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            self._confirm_quit()
            return True
        return False

    def _confirm_quit(self) -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE,
            text="Chiudere fast-gpt?",
        )
        dialog.set_property("secondary-text", "Il processo verrà terminato definitivamente.")
        dialog.add_button("Annulla", Gtk.ResponseType.CANCEL)
        quit_btn = dialog.add_button("Esci", Gtk.ResponseType.OK)
        quit_btn.add_css_class("destructive-action")
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        dialog.connect("response", self._on_quit_response)
        dialog.present()

    def _on_quit_response(self, dialog: Gtk.MessageDialog, response: int) -> None:
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            self.get_application().quit()

    # ------------------------------------------------------------------
    # Cambio provider / modello
    # ------------------------------------------------------------------

    def _rebuild_model_dropdown(self, provider_name: str, connect: bool = True) -> None:
        models = GEMINI_MODELS if provider_name == "gemini" else OPENROUTER_MODELS

        if connect:
            # Disconnetti temporaneamente per evitare ricorsione
            self._model_dd.disconnect_by_func(self._on_model_changed)

        model_strings = Gtk.StringList()
        for m in models:
            model_strings.append(m)
        self._model_dd.set_model(model_strings)

        current = self.config.get_model(provider_name)
        idx = models.index(current) if current in models else 0
        self._model_dd.set_selected(idx)

        if connect:
            self._model_dd.connect("notify::selected", self._on_model_changed)

    def _on_provider_changed(self, dd: Gtk.DropDown, _param) -> None:
        idx = dd.get_selected()
        names = ["gemini", "openrouter"]
        if idx < len(names):
            name = names[idx]
            self.config.set_provider(name)
            self._rebuild_model_dropdown(name)
            self._refresh_provider()
            self._update_thinking_visibility()

    def _on_model_changed(self, dd: Gtk.DropDown, _param) -> None:
        provider_name = self.config.provider
        models = GEMINI_MODELS if provider_name == "gemini" else OPENROUTER_MODELS
        idx = dd.get_selected()
        if idx < len(models):
            self.config.set_model(provider_name, models[idx])
            self._refresh_provider()

    def _refresh_provider(self) -> None:
        thinking_was_on = self._thinking_switch.get_active() if hasattr(self, "_thinking_switch") else False
        try:
            self.provider = get_provider(self.config)
        except Exception as exc:
            print(f"[fast-gpt] Provider init error: {exc}")
            self.provider = None
        # Ripristina lo stato del thinking switch sul nuovo provider
        if thinking_was_on:
            self._sync_thinking_to_provider()

    def _update_thinking_visibility(self) -> None:
        visible = self.config.provider == "gemini"
        self._thinking_sep.set_visible(visible)
        self._thinking_lbl.set_visible(visible)
        self._thinking_switch.set_visible(visible)

    def _on_thinking_toggled(self, _switch: "Gtk.Switch", _param) -> None:
        self._sync_thinking_to_provider()

    def _sync_thinking_to_provider(self) -> None:
        from .providers.gemini import GeminiProvider
        if isinstance(self.provider, GeminiProvider):
            self.provider.thinking_enabled = self._thinking_switch.get_active()

    # ------------------------------------------------------------------
    # Azioni UI
    # ------------------------------------------------------------------

    def _on_clear(self, _btn) -> None:
        self._buf.set_text("")
        self.history.clear()

    def _on_new_chat(self, _btn) -> None:
        self._buf.set_text("")
        self.history.clear()

    def _focus_entry_at_end(self) -> bool:
        """Grab focus sulla textarea di input."""
        self._input_tv.grab_focus()
        return False

    def focus_entry(self) -> None:
        """Chiamato dall'app quando la finestra viene portata in primo piano."""
        GLib.idle_add(self._focus_entry_at_end)

    def _center_on_screen(self) -> bool:
        """Centra la finestra sul monitor primario (funziona su X11)."""
        surface = self.get_surface()
        if surface is None:
            return False
        display = Gdk.Display.get_default()
        try:
            monitor = display.get_monitor_at_surface(surface)
        except Exception:
            monitor = display.get_monitors().get_item(0)
        if monitor is None:
            return False
        geom = monitor.get_geometry()
        w = self.get_width() or self.get_default_size()[0]
        h = self.get_height() or self.get_default_size()[1]
        x = geom.x + (geom.width - w) // 2
        y = geom.y + (geom.height - h) // 2
        try:
            surface.move(x, y)  # X11; no-op su Wayland
        except AttributeError:
            pass
        return False

    def _on_input_changed(self, buf) -> None:
        """Mostra/nasconde il placeholder in base al contenuto."""
        start, end = buf.get_bounds()
        self._placeholder_lbl.set_visible(buf.get_text(start, end, False) == "")

    def _on_input_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not shift:
            self._on_send(None)
            return True  # blocca l'inserimento del newline
        return False

    # ------------------------------------------------------------------
    # Invio messaggio e streaming
    # ------------------------------------------------------------------

    def _on_send(self, _widget) -> None:
        if self._is_streaming:
            return

        start, end = self._input_buf.get_bounds()
        text = self._input_buf.get_text(start, end, False).strip()
        if not text:
            return

        if self.provider is None:
            self._append_error(
                "Nessun provider configurato.\n"
                "Imposta la API key nel file .env oppure in "
                "~/.config/fast-gpt/config.json"
            )
            return

        self._input_buf.set_text("")
        self._set_ui_sensitive(False)
        self._is_streaming = True
        self._auto_scroll = True  # riprendi auto-scroll al nuovo messaggio

        # Mostra messaggio utente
        self._append_user_message(text)
        # Prepara blocco risposta AI
        self._begin_ai_block()

        # Snapshot della history PRIMA di aggiungere il nuovo messaggio
        history_snapshot = list(self.history)
        self.history.append({"role": "user", "content": text})

        # Thread di streaming
        threading.Thread(
            target=self._stream_worker,
            args=(text, history_snapshot),
            daemon=True,
        ).start()

    def _stream_worker(self, text: str, history_snapshot: list) -> None:
        """Gira in un thread background. Aggiorna la UI via GLib.idle_add."""
        provider = self.provider
        if provider is None:
            return

        collected: list[str] = []
        error: str | None = None

        try:
            for token in provider.stream(text, history_snapshot):
                collected.append(token)
                GLib.idle_add(self._on_token, token)
        except Exception as exc:
            error = str(exc)

        full_response = "".join(collected)
        if error:
            GLib.idle_add(self._on_stream_error, error)
        GLib.idle_add(self._on_stream_done, full_response)

    # ------------------------------------------------------------------
    # Animazione di caricamento
    # ------------------------------------------------------------------

    _SPINNER_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

    def _start_loading_animation(self) -> None:
        self._loading_frame = 0
        end_iter = self._buf.get_end_iter()
        start_offset = end_iter.get_offset()
        self._buf.insert(end_iter, " " + self._SPINNER_FRAMES[0])
        start_iter = self._buf.get_iter_at_offset(start_offset)
        self._loading_start_mark = self._buf.create_mark(
            "loading-start", start_iter, left_gravity=True
        )
        self._loading_timer_id = GLib.timeout_add(80, self._tick_loading)

    def _tick_loading(self) -> bool:
        if self._loading_start_mark is None:
            return False
        self._loading_frame = (self._loading_frame + 1) % len(self._SPINNER_FRAMES)
        start = self._buf.get_iter_at_mark(self._loading_start_mark)
        end = self._buf.get_end_iter()
        self._buf.delete(start, end)
        new_end = self._buf.get_end_iter()
        self._buf.insert(new_end, " " + self._SPINNER_FRAMES[self._loading_frame])
        return True

    def _stop_loading_animation(self) -> None:
        if self._loading_timer_id is not None:
            GLib.source_remove(self._loading_timer_id)
            self._loading_timer_id = None
        if self._loading_start_mark is not None:
            start = self._buf.get_iter_at_mark(self._loading_start_mark)
            end = self._buf.get_end_iter()
            self._buf.delete(start, end)
            self._buf.delete_mark(self._loading_start_mark)
            self._loading_start_mark = None

    # ------------------------------------------------------------------
    # Callback principali (main thread, via GLib.idle_add)
    # ------------------------------------------------------------------

    def _on_token(self, token: str) -> bool:
        """Aggiunge un token al buffer di testo."""
        if token == THINKING_START_TOKEN:
            self._stop_loading_animation()
            self._show_thinking_indicator()
            return False

        if token == THINKING_END_TOKEN:
            self._hide_thinking_indicator()
            return False

        self._stop_loading_animation()
        self._accumulated_ai_text += token

        if "\n" in token:
            # Linea completata: re-render markdown incrementale
            self._apply_markdown_to_ai_response(self._accumulated_ai_text)
        else:
            # Testo parziale: inserisci plain in attesa della fine della riga
            self._insert_tagged(token, "ai-text")

        self._schedule_scroll()
        return False  # non ripetere

    def _on_stream_error(self, error_msg: str) -> bool:
        self._stop_loading_animation()
        self._hide_thinking_indicator()
        self._insert_plain("\n")
        self._append_error(f"Errore API: {error_msg}")
        return False

    def _on_stream_done(self, full_response: str) -> bool:
        """Chiamato al termine dello streaming."""
        self._stop_loading_animation()
        self._hide_thinking_indicator()
        if full_response:
            self.history.append({"role": "assistant", "content": full_response})
            # Re-render finale: assicura che l'ultima riga (senza \n finale) sia formattata
            self._apply_markdown_to_ai_response(full_response)
        self._accumulated_ai_text = ""

        self._is_streaming = False
        self._set_ui_sensitive(True)
        self._focus_entry_at_end()
        return False

    # ------------------------------------------------------------------
    # Helpers per il buffer di testo
    # ------------------------------------------------------------------

    def _append_user_message(self, text: str) -> None:
        buf = self._buf
        if buf.get_char_count() > 0:
            self._insert_plain("\n\n")
        self._insert_tagged("Utente: ", "user-label")
        self._insert_tagged(text, "user-text")
        self._schedule_scroll()

    def _begin_ai_block(self) -> None:
        self._insert_plain("\n\n")
        self._insert_tagged("AI: ", "ai-label")
        # Marca l'inizio del testo AI (per la formattazione markdown incrementale)
        end_iter = self._buf.get_end_iter()
        if self._ai_response_start is None:
            self._ai_response_start = self._buf.create_mark(
                "ai-response-start", end_iter, left_gravity=True
            )
        else:
            self._buf.move_mark(self._ai_response_start, end_iter)
        self._accumulated_ai_text = ""
        self._start_loading_animation()
        self._schedule_scroll()

    def _show_thinking_indicator(self) -> None:
        if self._thinking_start_mark is not None:
            return

        start_iter = self._buf.get_end_iter()
        self._thinking_start_mark = self._buf.create_mark(
            "thinking-start", start_iter, left_gravity=True
        )
        self._insert_plain("\n")
        self._insert_tagged("Gemini sta pensando…", "system-text")
        end_iter = self._buf.get_end_iter()
        self._thinking_end_mark = self._buf.create_mark(
            "thinking-end", end_iter, left_gravity=False
        )
        self._schedule_scroll()

    def _hide_thinking_indicator(self) -> None:
        if self._thinking_start_mark is None or self._thinking_end_mark is None:
            return

        start = self._buf.get_iter_at_mark(self._thinking_start_mark)
        end = self._buf.get_iter_at_mark(self._thinking_end_mark)
        self._buf.delete(start, end)
        self._thinking_start_mark = None
        self._thinking_end_mark = None

    def _append_error(self, msg: str) -> None:
        if self._buf.get_char_count() > 0:
            self._insert_plain("\n\n")
        self._insert_tagged("⚠ ", "error-label")
        self._insert_tagged(msg, "error-text")
        self._schedule_scroll()

    def _insert_plain(self, text: str) -> None:
        end = self._buf.get_end_iter()
        self._buf.insert(end, text)

    def _insert_tagged(self, text: str, tag_name: str) -> None:
        """Inserisce testo alla fine del buffer e applica un tag."""
        buf = self._buf
        end = buf.get_end_iter()
        start_offset = end.get_offset()
        buf.insert(end, text)
        # Ricostruisce gli iteratori (l'insert li invalida)
        start = buf.get_iter_at_offset(start_offset)
        new_end = buf.get_end_iter()
        buf.apply_tag_by_name(tag_name, start, new_end)

    def _insert_multi_tagged(self, text: str, tags: list[str]) -> None:
        """Inserisce testo e applica più tag contemporaneamente."""
        buf = self._buf
        end = buf.get_end_iter()
        start_offset = end.get_offset()
        buf.insert(end, text)
        start = buf.get_iter_at_offset(start_offset)
        new_end = buf.get_end_iter()
        for tag in tags:
            buf.apply_tag_by_name(tag, start, new_end)

    # ------------------------------------------------------------------
    # Formattazione Markdown
    # ------------------------------------------------------------------

    # Pattern per elementi inline: **bold**, *italic*, `code`
    _INLINE_RE = re.compile(
        r'\*\*(.+?)\*\*'    # gruppo 1: **grassetto**
        r'|\*(.+?)\*'        # gruppo 2: *corsivo*
        r'|`([^`\n]+)`',     # gruppo 3: `codice inline`
        re.DOTALL,
    )

    def _apply_markdown_to_ai_response(self, text: str) -> None:
        """Cancella il testo plain dello streaming e lo reinserisce formattato."""
        if self._ai_response_start is None:
            return
        start = self._buf.get_iter_at_mark(self._ai_response_start)
        end = self._buf.get_end_iter()
        self._buf.delete(start, end)
        self._render_markdown(text)
        self._schedule_scroll()

    def _render_markdown(self, text: str) -> None:
        """Inserisce testo con formattazione markdown (block + inline)."""
        lines = text.split("\n")
        i = 0
        first_line = True
        while i < len(lines):
            line = lines[i]

            if not first_line:
                self._insert_plain("\n")
            first_line = False

            # ── Blocco codice (``` o ```lang ... ```) ────────────────
            if line.startswith("```"):
                lang = line[3:].strip()
                block: list[str] = []
                i += 1
                while i < len(lines) and not lines[i].startswith("```"):
                    block.append(lines[i])
                    i += 1
                if lang:
                    self._insert_tagged(lang + "\n", "md-code-lang")
                code_text = "\n".join(block)
                self._insert_multi_tagged(code_text, ["ai-text", "md-code-block"])
                i += 1  # salta la riga di chiusura ```
                continue

            # ── Intestazioni # ## ### ─────────────────────────────────
            heading = re.match(r"^(#{1,3})\s+(.*)", line)
            if heading:
                level = len(heading.group(1))
                tag = f"md-h{level}"
                self._insert_inline_markdown(heading.group(2), base_tag=tag)
                i += 1
                continue

            # ── Lista non ordinata (- * +) ───────────────────────────
            if re.match(r"^[-*+]\s", line):
                self._insert_tagged("• ", "md-list-bullet")
                self._insert_inline_markdown(line[2:])
                i += 1
                continue

            # ── Lista ordinata (1. 2. …) ─────────────────────────────
            ol = re.match(r"^(\d+)\.\s(.*)", line)
            if ol:
                self._insert_tagged(ol.group(1) + ". ", "md-list-bullet")
                self._insert_inline_markdown(ol.group(2))
                i += 1
                continue

            # ── Riga normale ─────────────────────────────────────────
            self._insert_inline_markdown(line)
            i += 1

    def _insert_inline_markdown(self, text: str, base_tag: str = "ai-text") -> None:
        """Inserisce una riga applicando bold/italic/code inline."""
        pos = 0
        for m in self._INLINE_RE.finditer(text):
            # testo prima del match
            if m.start() > pos:
                self._insert_tagged(text[pos:m.start()], base_tag)

            bold, italic, code = m.group(1), m.group(2), m.group(3)
            if bold is not None:
                self._insert_multi_tagged(bold, [base_tag, "md-bold"])
            elif italic is not None:
                self._insert_multi_tagged(italic, [base_tag, "md-italic"])
            elif code is not None:
                self._insert_multi_tagged(code, ["md-code"])

            pos = m.end()

        # testo rimanente
        if pos < len(text):
            self._insert_tagged(text[pos:], base_tag)

    # ------------------------------------------------------------------
    # Scroll automatico
    # ------------------------------------------------------------------

    _SCROLL_INTERVAL_MS = 120  # max ~8 scroll/sec → movimento più fluido/lento

    def _on_scroll_value_changed(self, adj) -> None:
        """Rileva se l'utente ha preso il controllo dello scroll."""
        if self._scroll_programmatic:
            return
        at_bottom = adj.get_value() >= adj.get_upper() - adj.get_page_size() - 20
        self._auto_scroll = at_bottom

    def _schedule_scroll(self) -> None:
        """Schedula un singolo scroll verso il basso (deduplica, rate-limited)."""
        if not self._auto_scroll or self._scroll_pending:
            return
        self._scroll_pending = True
        GLib.timeout_add(self._SCROLL_INTERVAL_MS, self._do_scroll)

    def _do_scroll(self) -> bool:
        self._scroll_pending = False
        if not self._auto_scroll:
            return False
        self._scroll_programmatic = True
        end = self._buf.get_end_iter()
        self._buf.move_mark(self._end_mark, end)
        self._tv.scroll_to_mark(self._end_mark, 0.0, True, 0.0, 1.0)
        # Resetta il flag dopo che GTK ha processato lo scroll
        GLib.idle_add(self._reset_scroll_programmatic)
        return False

    def _reset_scroll_programmatic(self) -> bool:
        self._scroll_programmatic = False
        return False

    # ------------------------------------------------------------------
    # Abilitazione UI
    # ------------------------------------------------------------------

    def _set_ui_sensitive(self, sensitive: bool) -> None:
        self._input_tv.set_sensitive(sensitive)
        self._send_btn.set_sensitive(sensitive)
        self._provider_dd.set_sensitive(sensitive)
        self._model_dd.set_sensitive(sensitive)
        self._thinking_switch.set_sensitive(sensitive)
