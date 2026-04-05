# fast-gpt — CLAUDE.md

Applicazione desktop Linux ultra-leggera per chat AI, costruita con Python 3 e GTK4.

## Struttura del progetto

```
fast-gpt/
├── main.py                        # Entry point — avvia FastGPTApp
├── style.css                      # Tema scuro GTK4 (palette Warm Earth / Sand)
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
chiama `window.present()` + `window.focus_entry()` — nessuna nuova finestra creata.

### Finestra (window.py)
- `set_decorated(False)` — nessuna barra del titolo di sistema
- `Gtk.WindowHandle` per il drag della finestra
- `set_hide_on_close(True)` + `Gtk.EventControllerKey` per Esc → `hide()`
- `Ctrl+Q` → dialog di conferma uscita definitiva (`get_application().quit()`)
- Dimensione predefinita: 960×720, centratura automatica al primo `show`
- Layout verticale: header | ScrolledWindow+TextView | input-card (TextView multiriga + toolbar)
- Tag del buffer per colori differenziati: `user-label`, `user-text`, `ai-label`, `ai-text`, `error-*`, `system-text`, tag markdown (`md-bold`, `md-italic`, `md-code`, `md-code-block`, `md-h1/2/3`, `md-list-bullet`, `md-code-lang`)

### Input multiriga
L'area di input è un `Gtk.TextView` (non un `Gtk.Entry`) contenuto in un `Gtk.ScrolledWindow`
che cresce fino a 140px. Un `Gtk.Label` sovrapposto funge da placeholder.
- **Enter** → invia il messaggio
- **Shift+Enter** → inserisce un a capo
- Toolbar inferiore: pulsante ⌫ (cancella conversazione), "＋ Nuova chat", pulsante "Run ↵"

### Thinking mode (Gemini)
`GeminiProvider` espone `thinking_enabled: bool`. Quando attivo, usa
`types.ThinkingConfig(include_thoughts=True, thinking_budget=2048)`.
Il provider emette due token speciali nel generatore:
- `THINKING_START_TOKEN` → mostra indicatore "Gemini sta pensando…" (tag `system-text`)
- `THINKING_END_TOKEN` → nasconde l'indicatore prima del testo risposta

Lo switch "Thinking" è visibile nell'header solo quando il provider attivo è Gemini;
viene nascosto automaticamente su OpenRouter.

### Animazione di caricamento
Tra l'invio e il primo token viene mostrata una spinner Braille (frame ogni 80ms)
gestita da `GLib.timeout_add`. La spinner viene rimossa al primo token ricevuto.

### Streaming token (window.py)
1. `_on_send()` lancia un `threading.Thread` (daemon)
2. Il thread chiama `provider.stream(text, history)` che è un generatore
3. Ogni token viene passato al main thread con `GLib.idle_add(self._on_token, token)`
4. `_on_token()` accumula il testo in `_accumulated_ai_text`; se il token contiene `\n`
   esegue un re-render markdown completo del blocco AI; altrimenti inserisce plain
5. Lo scroll usa `_schedule_scroll()` con rate-limit a 120ms e deduplica flag;
   lo scroll automatico si disattiva se l'utente scrolla verso l'alto
6. Al termine: `GLib.idle_add(self._on_stream_done, full_response)` esegue
   un re-render markdown finale per formattare l'ultima riga

### Formattazione Markdown
`_render_markdown(text)` supporta:
- Blocchi codice (` ``` ` con lingua opzionale) → tag `md-code-block` + `md-code-lang`
- Intestazioni `#`, `##`, `###` → tag `md-h1/2/3`
- Liste non ordinate (`-`, `*`, `+`) e ordinate (`1.`) → tag `md-list-bullet`
- Inline: `**grassetto**` → `md-bold`, `*corsivo*` → `md-italic`, `` `code` `` → `md-code`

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
- Usa `client.chats.create(model=..., history=..., config=chat_config)` + `send_message_stream(...)`
- Lazy init del client per non rallentare lo startup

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

**Gemini:** `gemini-flash-latest`, `gemini-2.0-flash`, `gemini-2.5-flash` (default), `gemini-2.5-flash-lite`, `gemini-2.5-pro-exp-03-25`, `gemini-1.5-pro`, `gemini-1.5-flash`

**OpenRouter:** `openai/gpt-4o-mini` (default), `openai/gpt-4o`, `anthropic/claude-3.5-haiku`, `anthropic/claude-sonnet-4-5`, `meta-llama/llama-3.3-70b-instruct`, `google/gemini-flash-1.5`, `mistralai/mistral-nemo`

## File di configurazione

**`~/.config/fast-gpt/config.json`** (o `.env` nel progetto):

```json
{
  "provider": "gemini",
  "gemini": {
    "api_key": "...",
    "model": "gemini-2.5-flash"
  },
  "openrouter": {
    "api_key": "...",
    "model": "openai/gpt-4o-mini"
  }
}
```

## Note tecniche

- RAM target: < 60 MB (nessun Electron, nessun framework pesante)
- Il tema CSS usa la palette **Warm Earth / Sand** (`--bg #262624`, `--accent #c9a97a`, `--error #c97a5a`)
- La finestra è trasparente a livello GTK (`window { background: transparent }`) e
  il `border-radius` del `#root` funziona su desktop con compositing (GNOME/Mutter)
- La history della conversazione è in memoria (non persistita su disco)
- Il CSS include un fallback inline (`_FALLBACK_CSS`) usato se `style.css` non viene trovato
