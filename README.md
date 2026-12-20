# NOCTURNE

An ASCII music player for the terminal. Local files, ASCII album cover,
live block spectrum, synced lyrics, and a Musixmatch-style lyrics sync
editor — line-by-line or word-by-word, your choice at the start.

موزیک‌پلیر ASCII برای ترمینال Arch؛ کاور آلبوم ASCII، طیف صدای زنده،
لیریک همگام و متن کامل، ادیتور سینک لیریک خط‌به‌خط یا کلمه‌به‌کلمه،
تم آماده و رنگ کاملاً دلخواه.

![NOCTURNE](screenshot.png)

## Install (Arch)

```bash
git clone https://github.com/Yassin8668/nocturne.git
cd nocturne
./install.sh
nocturne ~/Music
```

Update later with just:

```bash
cd nocturne && git pull
```

(the installed `nocturne` command is a symlink into this repo)

Dependencies: `python`, `ffmpeg`, `mpv` (the installer pulls them with
pacman if missing). No Python packages — stdlib only. If mpv is absent,
ffplay is used as a fallback player.

## Player keys

| Key | Action |
|---|---|
| `space` | play / pause |
| `←` `→` | seek ∓5s (shift: ∓30s) |
| `n` / `p` | next / previous track |
| `+` / `-` | volume |
| `l` | lyrics: synced typewriter ⇄ full text |
| `f` / `F` | Persian translation under the lyrics on/off / edit it in nano |
| `e` | lyrics sync editor |
| `g` / `G` | community lyrics: browse + use others' / share yours to the database |
| `o` | library / add music |
| `t` | themes + custom colors |
| `?` | help |
| `q` | quit |

Adding music: `nocturne <file-or-folder>`, or inside the app `o` → `a`
and browse. A `.lrc` file sitting next to an audio file is picked up
automatically. Cover art is read from the file's embedded picture and
rendered as ASCII; tracks without a cover get a generated night scene,
or set your own image from the library with `c`.

## Lyrics sync editor

Press `e`, then choose **[1] LINE BY LINE** or **[2] WORD BY WORD**.

- No lyrics yet? `E` opens nano to write/paste them (Ctrl+O save, Ctrl+X exit) (one line
  per row), `I` imports a `.txt` or `.lrc` file.
- `P` play/pause, `space` taps the current line/word timing.
- `backspace` undo, `↑↓` select a line, `[` `]` nudge it ∓0.10s,
  `,` `.` shift the whole lyrics offset ∓0.10s.
- `R` clears timings and restarts from 0:00. `s` saves.

English lyrics get a Persian translation under each line (online once, then cached in `~/.local/share/nocturne/translations.json`; `F` edits the current line in nano). Saved lyrics are standard enhanced `.lrc` (word timings included), the
same format the iPhone version will read — sync on Arch, play anywhere.

## Themes

Press `t`. Six presets: **GHOST** (charcoal + cold blue), **BLOOD MOON**,
**TERMINAL**, **VIOLET NIGHT**, **OLD PAPER**, **MONO**.

`tab` switches to **CUSTOM COLOR**: accent, background and text as hex
(`enter` to type a color, `←→` to nudge), glow level, and the ASCII
charset (BLOCKS / CLASSIC / DOTS). Everything previews live.

`c` copies a theme code (also saved to
`~/.config/nocturne/theme-code.txt`), `i` imports one — the bridge for
carrying your exact theme to the iPhone version.

## Data

- Library + synced lyrics: `~/.local/share/nocturne/`
- Theme + settings: `~/.config/nocturne/`
- Your audio files are never modified or copied.

## Demo

`demo/` contains a generated track with synced lyrics so the first
launch already sings. Regenerate it with `python3 demo/make_demo.py`.

## Tests

```bash
python3 tests/test_nocturne.py
```

made by Ghost
