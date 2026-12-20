#!/usr/bin/env bash
# NOCTURNE installer for Arch Linux. made by Ghost
set -euo pipefail
cd "$(dirname "$0")"

missing=()
command -v python3 >/dev/null || missing+=(python)
command -v ffmpeg  >/dev/null || missing+=(ffmpeg)
command -v ffprobe >/dev/null || missing+=(ffmpeg)
command -v mpv     >/dev/null || missing+=(mpv)
command -v nano    >/dev/null || missing+=(nano)

if ((${#missing[@]})); then
    echo "Installing dependencies: ${missing[*]}"
    sudo pacman -S --needed "${missing[@]}"
fi

mkdir -p "$HOME/.local/bin"
chmod +x nocturne.py
ln -sf "$(pwd)/nocturne.py" "$HOME/.local/bin/nocturne"

# Demo track so the first launch already sings.
mkdir -p "$HOME/Music/Nocturne Demo"
cp -n "demo/Midnight Signal - Night Drive.mp3" "$HOME/Music/Nocturne Demo/" 2>/dev/null || true
cp -n "demo/Midnight Signal - Night Drive.lrc" "$HOME/Music/Nocturne Demo/" 2>/dev/null || true

echo
echo "NOCTURNE installed → ~/.local/bin/nocturne"
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) echo "Note: ~/.local/bin is not on your PATH yet. Add it in your shell config." ;;
esac
echo
echo "Try it:"
echo "  nocturne ~/Music"
echo "  nocturne \"\$HOME/Music/Nocturne Demo/Midnight Signal - Night Drive.mp3\""
