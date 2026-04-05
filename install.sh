#!/usr/bin/env bash
# ============================================================
# fast-gpt installer — Ubuntu / Debian
# ============================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "╔══════════════════════════════╗"
echo "║   fast-gpt  —  installer     ║"
echo "╚══════════════════════════════╝"
echo ""

# ── 1. Dipendenze di sistema ─────────────────────────────────
if command -v apt-get &>/dev/null; then
    echo "[1/4] Installazione dipendenze di sistema (GTK4 + PyGObject)…"
    sudo apt-get update -qq
    sudo apt-get install -y \
        python3 \
        python3-pip \
        python3-gi \
        python3-gi-cairo \
        gir1.2-gtk-4.0 \
        libgtk-4-dev
else
    echo "[!] apt-get non trovato — installa manualmente:"
    echo "    PyGObject, GTK 4, gir1.2-gtk-4.0"
fi

# ── 2. Dipendenze Python ─────────────────────────────────────
echo ""
echo "[2/4] Installazione dipendenze Python…"
pip3 install --user --quiet \
    "google-genai>=1.0.0" \
    "openai>=1.0.0"

# ── 3. Configurazione ────────────────────────────────────────
echo ""
echo "[3/4] Configurazione iniziale…"

CONFIG_DIR="$HOME/.config/fast-gpt"
mkdir -p "$CONFIG_DIR"

if [[ ! -f "$SCRIPT_DIR/.env" ]]; then
    cp "$SCRIPT_DIR/.env.example" "$SCRIPT_DIR/.env"
    echo "    → Creato .env  (inserisci le tue API key)"
fi

if [[ ! -f "$CONFIG_DIR/config.json" ]]; then
    cp "$SCRIPT_DIR/config.json.example" "$CONFIG_DIR/config.json"
    echo "    → Creato ~/.config/fast-gpt/config.json"
fi

# ── 4. Launcher .desktop ─────────────────────────────────────
echo ""
echo "[4/4] Creazione launcher .desktop…"

DESKTOP_DIR="$HOME/.local/share/applications"
mkdir -p "$DESKTOP_DIR"

cat > "$DESKTOP_DIR/fast-gpt.desktop" << EOF
[Desktop Entry]
Name=fast-gpt
Comment=Chat AI ultra-leggera
Exec=python3 $SCRIPT_DIR/main.py
Icon=utilities-terminal
Terminal=false
Type=Application
Categories=Utility;Network;
StartupNotify=false
EOF

echo "    → $DESKTOP_DIR/fast-gpt.desktop"

# ── Riepilogo ────────────────────────────────────────────────
echo ""
echo "╔══════════════════════════════════════════════════════╗"
echo "║  Installazione completata!                           ║"
echo "╠══════════════════════════════════════════════════════╣"
echo "║  Prossimi passi:                                     ║"
echo "║                                                      ║"
echo "║  1. Inserisci le API key in:                         ║"
echo "║     $SCRIPT_DIR/.env"
echo "║                                                      ║"
echo "║  2. Avvia l'app:                                     ║"
echo "║     python3 $SCRIPT_DIR/main.py"
echo "║                                                      ║"
echo "║  3. Imposta una scorciatoia da tastiera globale:     ║"
echo "║     GNOME → Impostazioni → Tastiera →                ║"
echo "║     Scorciatoie personalizzate → Aggiungi            ║"
echo "║     Comando: python3 $SCRIPT_DIR/main.py"
echo "║     Suggerito: Super+G oppure Ctrl+Alt+G             ║"
echo "╚══════════════════════════════════════════════════════╝"
