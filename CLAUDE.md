# fast-gpt — CLAUDE.md

Applicazione desktop Linux ultra-leggera per chat AI, costruita con Python 3 e GTK4.

## Struttura del progetto

```
fast-gpt/
├── main.py                        # Entry point — avvia FastGPTApp
├── style.css                      # Tema scuro GTK4 (palette Catppuccin Mocha)
├── requirements.txt               # Dipendenze pip (google-genai, openai)
├── .env.example                   # Template API keys
├── config.json.example            # Template configurazione JSON
├── install.sh                     # Script installazione (apt + pip + .desktop)
└── fast_gpt/
    ├── __init__.py
    ├── app.py                     # Gtk.Application — single-instance via DBus
    ├── config.py                  # Lettura .env + ~/.config/fast-gpt/config.json
    ├── window.py                  # Finestra principale GTK4
    └── providers/
        ├── __init__.py            # Factory: get_provider(config)
        ├── base.py                # Classe astratta BaseProvider
        ├── gemini.py              # Google Gemini (SDK google-genai)
        └── openrouter.py          # OpenRouter (SDK openai con base_url override)
```

## Architettura

### Single instance (app.py)
`FastGPTApp` estende `Gtk.Application` con `application_id="com.fastgpt.app"`.
Il sistema DBus garantisce che esista un solo processo. Alla seconda invocazione
(es. da scorciatoia tastiera), il processo esistente riceve `do_activate()` e
chiama `window.present()` — nessuna nuova finestra creata.

### Finestra (window.py)
- `set_decorated(False)` — nessuna barra del titolo di sistema
- `Gtk.WindowHandle` per il drag della finestra
- `set_keep_above(True)` — sempre in primo piano
- `set_hide_on_close(True)` + `Gtk.EventControllerKey` per Esc → `hide()`
- Layout verticale: header | ScrolledWindow+TextView | separatore | Entry+Button
- Tag del buffer (`user-label`, `user-text`, `ai-label`, `ai-text`, `error-*`) per colori differenziati

### Streaming token (window.py)
1. `_on_send()` lancia un `threading.Thread` (daemon)
2. Il thread chiama `provider.stream(text, history)` che è un generatore
3. Ogni token viene passato al main thread con `GLib.idle_add(self._on_token, token)`
4. `_on_token()` inserisce il testo nel `Gtk.TextBuffer` e schedula uno scroll
5. Lo scroll usa `_schedule_scroll()` con flag deduplica per non accodare troppi idle
6. Al termine: `GLib.idle_add(self._on_stream_done, full_response)`

### Configurazione (config.py)
Priorità (dal basso verso l'alto, l'ultimo vince):
1. Valori predefiniti hardcoded (`_DEFAULTS`)
2. `~/.config/fast-gpt/config.json`
3. File `.env` nella directory del progetto (parser minimale, no dipendenze)
4. Variabili d'ambiente (`GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `FAST_GPT_PROVIDER`)

### Provider (providers/)
Entrambi implementano `BaseProvider.stream(message, history) -> Generator[str]`.

**GeminiProvider** — usa `google.genai`:
- Converte la history nel formato Gemini (`role: "model"` invece di `"assistant"`, `parts` come lista di dict `{"text": ...}`)
- Usa `client.chats.create(model=..., history=...)` + `send_message_stream(...)`

**OpenRouterProvider** — usa `openai.OpenAI` con `base_url="https://openrouter.ai/api/v1"`:
- Header aggiuntivi `HTTP-Referer` e `X-Title` richiesti da OpenRouter
- Lazy init del client per non rallentare lo startup

## Dipendenze

| Dipendenza | Installazione |
|---|---|
| Python 3.10+ | sistema |
| PyGObject (gi) + GTK4 | `sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0` |
| google-genai | `pip install google-genai` |
| openai | `pip install openai` |

## Avvio rapido

```bash
# Dipendenze
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0
pip install --user google-genai openai

# API keys
cp .env.example .env
# → edita .env

# Avvio
python3 main.py
```

## Scorciatoia tastiera globale (GNOME)

Impostazioni → Tastiera → Scorciatoie personalizzate:
- Comando: `python3 /percorso/assoluto/fast-gpt/main.py`
- Tasto suggerito: `Super+G` o `Ctrl+Alt+G`

La seconda pressione mostra la finestra già aperta (istantaneo, nessun nuovo processo).

## Modelli disponibili

Definiti in `fast_gpt/config.py` come liste `GEMINI_MODELS` e `OPENROUTER_MODELS`.
Per aggiungere un modello basta aggiungere la stringa alla lista corrispondente.

## File di configurazione

**`~/.config/fast-gpt/config.json`** (o `.env` nel progetto):

```json
{
  "provider": "gemini",
  "gemini": {
    "api_key": "...",
    "model": "gemini-2.0-flash"
  },
  "openrouter": {
    "api_key": "...",
    "model": "openai/gpt-4o-mini"
  }
}
```

## Note tecniche

- RAM target: < 60 MB (nessun Electron, nessun framework pesante)
- Il tema CSS usa la palette **Catppuccin Mocha** (#1e1e2e, #cdd6f4, #cba6f7…)
- La finestra è trasparente a livello GTK (`window { background: transparent }`) e
  il `border-radius` del `#root` funziona su desktop con compositing (GNOME/Mutter)
- La history della conversazione è in memoria (non persistita su disco)
