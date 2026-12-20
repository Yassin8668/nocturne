#!/usr/bin/env python3
"""
NOCTURNE — an ASCII music player for the terminal.

Local files only. ASCII album cover, live block spectrum, synced lyrics,
a Musixmatch-style lyrics sync editor (line-by-line or word-by-word),
preset themes and fully custom colors.

Dependencies: Python 3.10+ (stdlib only), ffmpeg/ffprobe, and mpv
(ffplay is used as a fallback player when mpv is missing).

made by Ghost
"""

from __future__ import annotations

import argparse
import base64
import copy
import curses
import hashlib
import json
import math
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

VERSION = "1.2.1"
AUDIO_EXTS = {".mp3", ".flac", ".ogg", ".opus", ".m4a", ".aac", ".wav", ".wma", ".aiff", ".alac"}

CHARSETS = {
    "BLOCKS": " .:-=+*#%@",
    "CLASSIC": " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$",
    "DOTS": " .·:⁚•●",
}
# Spectrum columns always use block shades, whatever the cover charset is.
SPECTRUM_CHARS = " ░▒▓█"

THEMES = {
    "GHOST":        {"accent": "#a1c9fd", "bg": "#101216", "text": "#e8e6df", "glow": 4, "charset": "BLOCKS"},
    "BLOOD MOON":   {"accent": "#c0392b", "bg": "#120d0d", "text": "#e8ddd8", "glow": 5, "charset": "BLOCKS"},
    "TERMINAL":     {"accent": "#7ee787", "bg": "#0a0f0a", "text": "#d3f8db", "glow": 4, "charset": "CLASSIC"},
    "VIOLET NIGHT": {"accent": "#b392f0", "bg": "#100d16", "text": "#e6def2", "glow": 5, "charset": "BLOCKS"},
    "OLD PAPER":    {"accent": "#d9b380", "bg": "#161009", "text": "#f0e2c8", "glow": 2, "charset": "CLASSIC"},
    "MONO":         {"accent": "#f2f2f2", "bg": "#0a0a0a", "text": "#e8e8e8", "glow": 3, "charset": "DOTS"},
}
THEME_ORDER = list(THEMES.keys())


# --------------------------------------------------------------------------- #
# Small utilities
# --------------------------------------------------------------------------- #

def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def fmt_time(sec: float) -> str:
    sec = max(0, int(sec or 0))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def fmt_lrc_time(sec: float) -> str:
    sec = max(0.0, sec)
    return f"{int(sec // 60):02d}:{sec % 60:05.2f}"


def hex_to_rgb(h: str):
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h or ""):
        return None
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb) -> str:
    return "#" + "".join(f"{clamp(int(c), 0, 255):02x}" for c in rgb)


def blend(a, b, t: float):
    """Blend rgb tuple a toward b by t (0..1)."""
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def data_dir() -> Path:
    env = os.environ.get("NOCTURNE_HOME")
    if env:
        return Path(env).expanduser()
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "nocturne"


def config_dir() -> Path:
    env = os.environ.get("NOCTURNE_HOME")
    if env:
        return Path(env).expanduser() / "config"
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "nocturne"


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return copy.deepcopy(default)


def save_json(path: Path, obj) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


def track_key(path: str) -> str:
    return hashlib.sha1(str(Path(path).expanduser().resolve()).encode()).hexdigest()[:16]


# --------------------------------------------------------------------------- #
# Metadata + cover art (via ffprobe/ffmpeg, no Python deps)
# --------------------------------------------------------------------------- #

def probe_track(path: str) -> dict:
    title, artist, duration = Path(path).stem, "", 0.0
    if shutil.which("ffprobe"):
        try:
            out = subprocess.run(
                ["ffprobe", "-v", "quiet", "-print_format", "json",
                 "-show_format", "-show_streams", path],
                capture_output=True, text=True, timeout=10)
            info = json.loads(out.stdout or "{}")
            tags = (info.get("format") or {}).get("tags") or {}
            tags = {k.lower(): v for k, v in tags.items()}
            title = tags.get("title") or title
            artist = tags.get("artist") or tags.get("album_artist") or ""
            duration = float((info.get("format") or {}).get("duration") or 0)
        except Exception:
            pass
    return {"path": str(Path(path).expanduser()), "title": title,
            "artist": artist, "duration": duration}


def _ffmpeg_gray(src: str, w: int, h: int, is_image: bool):
    """Decode an image (or attached cover) to a w*h grayscale byte field."""
    if not shutil.which("ffmpeg"):
        return None
    cmd = ["ffmpeg", "-v", "quiet", "-i", src]
    if not is_image:
        cmd += ["-an"]
    cmd += ["-vf", f"scale={w}:{h}:force_original_aspect_ratio=disable,format=gray",
            "-frames:v", "1", "-f", "rawvideo", "-"]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=15)
        if len(out.stdout) >= w * h:
            return out.stdout[:w * h]
    except Exception:
        pass
    return None


def generated_cover_field(seed: str, w: int, h: int) -> bytes:
    """A deterministic night scene: moon, stars, ridge line. For coverless tracks."""
    rnd = int(hashlib.sha1(seed.encode()).hexdigest()[:8], 16)
    field = bytearray(w * h)
    moon_x, moon_y, moon_r = int(w * 0.72), int(h * 0.30), max(2, int(h * 0.20))
    for y in range(h):
        ridge = h * 0.78 + math.sin(y * 0.0 + rnd % 7) * 0  # base line
        for x in range(w):
            v = 18 + int(30 * (1 - y / max(1, h)))
            # stars
            s = (x * 73856093) ^ (y * 19349663) ^ rnd
            if s % 89 == 0 and y < h * 0.7:
                v = 150 + (s % 80)
            # moon
            d = math.hypot((x - moon_x) / 2.0, y - moon_y)
            if d < moon_r:
                v = 225 - int(40 * d / moon_r)
            elif d < moon_r + 1.5:
                v = max(v, 110)
            # ridge / mountains
            peak = h * 0.72 + math.sin(x * 0.35 + (rnd % 13)) * h * 0.05 \
                + math.sin(x * 0.11 + (rnd % 5)) * h * 0.06
            if y > peak:
                v = 55 + int(35 * (y - peak) / max(1.0, h - peak))
            field[y * w + x] = clamp(v, 0, 255)
    return bytes(field)


def cover_ascii(track: dict, w: int, h: int, charset_name: str):
    """Return list of h strings, each w chars, for the track cover."""
    w, h = max(8, w), max(4, h)
    field = None
    custom = track.get("cover_image")
    if custom and Path(custom).expanduser().exists():
        field = _ffmpeg_gray(str(Path(custom).expanduser()), w, h, is_image=True)
    if field is None and Path(track["path"]).exists():
        field = _ffmpeg_gray(track["path"], w, h, is_image=False)
    if field is None:
        field = generated_cover_field(track.get("title", "") + track["path"], w, h)
    chars = CHARSETS.get(charset_name, CHARSETS["BLOCKS"])
    lo, hi = min(field), max(field)
    span = max(1, hi - lo)
    lines = []
    for y in range(h):
        row = []
        for x in range(w):
            v = (field[y * w + x] - lo) / span
            if v < 0.10:  # keep near-black backgrounds truly empty
                row.append(" ")
                continue
            v = ((v - 0.10) / 0.90) ** 0.85  # gentle lift so glyphs stay visible
            idx = clamp(int(v * len(chars)), 0, len(chars) - 1)
            row.append(chars[idx])
        lines.append("".join(row))
    return lines


# --------------------------------------------------------------------------- #
# Lyrics: LRC + enhanced (word-timed) LRC
# --------------------------------------------------------------------------- #

LRC_LINE = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)")
LRC_WORD = re.compile(r"<(\d+):(\d+(?:\.\d+)?)>([^<]*)")
LRC_OFFSET = re.compile(r"\[offset:\s*([+-]?\d+)\s*\]", re.I)


def parse_lrc(text: str):
    """Return (lines, offset_seconds). lines: [{time, text, words:[{w,time}]}]"""
    offset = 0.0
    m = LRC_OFFSET.search(text or "")
    if m:
        offset = int(m.group(1)) / 1000.0
    lines = []
    for raw in (text or "").splitlines():
        m = LRC_LINE.match(raw.strip())
        if not m:
            continue
        t = int(m.group(1)) * 60 + float(m.group(2))
        body = m.group(3).strip()
        words = []
        for wm in LRC_WORD.finditer(body):
            wt = int(wm.group(1)) * 60 + float(wm.group(2))
            word = wm.group(3).strip()
            if word:
                words.append({"w": word, "time": wt})
        plain = LRC_WORD.sub(lambda mm: mm.group(3), body).strip()
        plain = re.sub(r"\s+", " ", plain)
        if not words and plain:
            words = [{"w": w, "time": None} for w in plain.split(" ")]
        lines.append({"time": t, "text": plain, "words": words})
    lines.sort(key=lambda ln: ln["time"] if ln["time"] is not None else 1e9)
    return lines, offset


def format_lrc(lines, offset: float, title: str = "", artist: str = "") -> str:
    out = []
    if title:
        out.append(f"[ti:{title}]")
    if artist:
        out.append(f"[ar:{artist}]")
    out.append("[by:NOCTURNE]")
    if offset:
        out.append(f"[offset:{int(round(offset * 1000)):+d}]")
    for ln in lines:
        if ln.get("time") is None:
            continue
        words = ln.get("words") or []
        if words and all(w.get("time") is not None for w in words):
            body = " ".join(f"<{fmt_lrc_time(w['time'])}>{w['w']}" for w in words)
        else:
            body = ln.get("text", "")
        out.append(f"[{fmt_lrc_time(ln['time'])}]{body}")
    return "\n".join(out) + "\n"


def plain_to_lines(text: str):
    lines = []
    for raw in (text or "").splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        # Allow importing an LRC as plain text too.
        if LRC_LINE.match(s):
            parsed, _ = parse_lrc(text)
            return parsed
        lines.append({"time": None, "text": s,
                      "words": [{"w": w, "time": None} for w in s.split(" ")]})
    return lines


# --------------------------------------------------------------------------- #
# Persian translation of the lyrics (same feature as the iPhone version).
# Lines are translated in the background, cached on disk, and shown under
# the English line. Most terminals do not shape Arabic script, so the text
# is shaped + reordered here; NOCTURNE_FA_RAW=1 disables that for terminals
# with proper bidi support.
# --------------------------------------------------------------------------- #
_FA_FORMS = {  # letter: (isolated, final, initial, medial)
    "ء": ("\ufe80",) * 4,
    "آ": ("\ufe81", "\ufe82", "\ufe81", "\ufe82"),
    "أ": ("\ufe83", "\ufe84", "\ufe83", "\ufe84"),
    "ؤ": ("\ufe85", "\ufe86", "\ufe85", "\ufe86"),
    "إ": ("\ufe87", "\ufe88", "\ufe87", "\ufe88"),
    "ئ": ("\ufe89", "\ufe8a", "\ufe8b", "\ufe8c"),
    "ا": ("\ufe8d", "\ufe8e", "\ufe8d", "\ufe8e"),
    "ب": ("\ufe8f", "\ufe90", "\ufe91", "\ufe92"),
    "ة": ("\ufe93", "\ufe94", "\ufe93", "\ufe94"),
    "ت": ("\ufe95", "\ufe96", "\ufe97", "\ufe98"),
    "ث": ("\ufe99", "\ufe9a", "\ufe9b", "\ufe9c"),
    "ج": ("\ufe9d", "\ufe9e", "\ufe9f", "\ufea0"),
    "ح": ("\ufea1", "\ufea2", "\ufea3", "\ufea4"),
    "خ": ("\ufea5", "\ufea6", "\ufea7", "\ufea8"),
    "د": ("\ufea9", "\ufeaa", "\ufea9", "\ufeaa"),
    "ذ": ("\ufeab", "\ufeac", "\ufeab", "\ufeac"),
    "ر": ("\ufead", "\ufeae", "\ufead", "\ufeae"),
    "ز": ("\ufeaf", "\ufeb0", "\ufeaf", "\ufeb0"),
    "س": ("\ufeb1", "\ufeb2", "\ufeb3", "\ufeb4"),
    "ش": ("\ufeb5", "\ufeb6", "\ufeb7", "\ufeb8"),
    "ص": ("\ufeb9", "\ufeba", "\ufebb", "\ufebc"),
    "ض": ("\ufebd", "\ufebe", "\ufebf", "\ufec0"),
    "ط": ("\ufec1", "\ufec2", "\ufec3", "\ufec4"),
    "ظ": ("\ufec5", "\ufec6", "\ufec7", "\ufec8"),
    "ع": ("\ufec9", "\ufeca", "\ufecb", "\ufecc"),
    "غ": ("\ufecd", "\ufece", "\ufecf", "\ufed0"),
    "ف": ("\ufed1", "\ufed2", "\ufed3", "\ufed4"),
    "ق": ("\ufed5", "\ufed6", "\ufed7", "\ufed8"),
    "ك": ("\ufed9", "\ufeda", "\ufedb", "\ufedc"),
    "ل": ("\ufedd", "\ufede", "\ufedf", "\ufee0"),
    "م": ("\ufee1", "\ufee2", "\ufee3", "\ufee4"),
    "ن": ("\ufee5", "\ufee6", "\ufee7", "\ufee8"),
    "ه": ("\ufee9", "\ufeea", "\ufeeb", "\ufeec"),
    "و": ("\ufeed", "\ufeee", "\ufeed", "\ufeee"),
    "ى": ("\ufeef", "\ufef0", "\ufeef", "\ufef0"),
    "ي": ("\ufef1", "\ufef2", "\ufef3", "\ufef4"),
    "پ": ("\ufb56", "\ufb57", "\ufb58", "\ufb59"),
    "چ": ("\ufb7a", "\ufb7b", "\ufb7c", "\ufb7d"),
    "ژ": ("\ufb8a", "\ufb8b", "\ufb8a", "\ufb8b"),
    "ک": ("\ufb8e", "\ufb8f", "\ufb90", "\ufb91"),
    "گ": ("\ufb92", "\ufb93", "\ufb94", "\ufb95"),
    "ی": ("\ufbfc", "\ufbfd", "\ufbfe", "\ufbff"),
}
_FA_LAM_ALEF = {"آ": ("\ufef5", "\ufef6"), "أ": ("\ufef7", "\ufef8"),
                "إ": ("\ufef9", "\ufefa"), "ا": ("\ufefb", "\ufefc")}
_FA_NO_JOIN_NEXT = set("ءآأؤإاةدذرزژوى")  # right-joining only


def _fa_shape_word(word: str) -> str:
    out, i = [], 0
    letters = [c for c in word if not ("\u064b" <= c <= "\u0652")]
    while i < len(letters):
        c = letters[i]
        if c not in _FA_FORMS:
            out.append(c); i += 1; continue
        prev = letters[i - 1] if i else ""
        joins_prev = prev in _FA_FORMS and prev not in _FA_NO_JOIN_NEXT
        if c == "ل" and i + 1 < len(letters) and letters[i + 1] in _FA_LAM_ALEF:
            iso, fin = _FA_LAM_ALEF[letters[i + 1]]
            out.append(fin if joins_prev else iso)
            i += 2; continue
        nxt = letters[i + 1] if i + 1 < len(letters) else ""
        joins_next = c not in _FA_NO_JOIN_NEXT and nxt in _FA_FORMS
        form = (3 if joins_prev and joins_next else
                1 if joins_prev else 2 if joins_next else 0)
        out.append(_FA_FORMS[c][form]); i += 1
    return "".join(reversed(out))


def fa_display(text: str) -> str:
    """Shape Persian for the terminal and put it in visual (RTL) order."""
    if os.environ.get("NOCTURNE_FA_RAW"):
        return text
    text = text.replace("\u200c", " ").replace("\u200d", "")
    words = text.split()
    shaped = [_fa_shape_word(w) if any(c in _FA_FORMS for c in w) else w
              for w in words]
    return " ".join(reversed(shaped))


def is_persian(text: str) -> bool:
    return any("\u0600" <= c <= "\u06ff" for c in text or "")


def _translate_google(texts):
    q = urllib.parse.quote("\n".join(texts))
    url = ("https://translate.googleapis.com/translate_a/single"
           f"?client=gtx&sl=en&tl=fa&dt=t&q={q}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read().decode("utf-8"))
    out = "".join(seg[0] or "" for seg in data[0]).split("\n")
    out = [o.strip() for o in out]
    if len(out) != len(texts):
        raise ValueError("line mismatch")
    return out


def _translate_mymemory(texts):
    out = []
    for text in texts:
        q = urllib.parse.quote(text)
        url = f"https://api.mymemory.translated.net/get?langpair=en%7Cfa&q={q}"
        with urllib.request.urlopen(url, timeout=15) as r:
            data = json.loads(r.read().decode("utf-8"))
        t = (data.get("responseData") or {}).get("translatedText") or ""
        if not t or "MYMEMORY WARNING" in t:
            raise ValueError("mymemory quota")
        out.append(t.strip())
    return out


def translate_lines(texts):
    try:
        return _translate_google(texts)
    except Exception:
        return _translate_mymemory(texts)


# --------------------------------------------------------------------------- #
# Theme codes (share a theme between Arch and the iPhone version)
# --------------------------------------------------------------------------- #

def theme_to_code(theme: dict) -> str:
    payload = json.dumps(theme, separators=(",", ":")).encode()
    return "NOCTURNE1:" + base64.urlsafe_b64encode(payload).decode().rstrip("=")


def code_to_theme(code: str):
    code = (code or "").strip()
    if code.startswith("NOCTURNE1:"):
        code = code[len("NOCTURNE1:"):]
    try:
        pad = "=" * (-len(code) % 4)
        theme = json.loads(base64.urlsafe_b64decode(code + pad))
        for key in ("accent", "bg", "text"):
            if hex_to_rgb(str(theme.get(key, ""))) is None:
                return None
        theme["glow"] = clamp(int(theme.get("glow", 4)), 0, 10)
        if theme.get("charset") not in CHARSETS:
            theme["charset"] = "BLOCKS"
        return theme
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# Live spectrum: parallel ffmpeg decode, paced by the playback clock
# --------------------------------------------------------------------------- #

FFT_SIZE = 1024
SAMPLE_RATE = 22050
_BAND_EDGES = None


def _fft(values):
    n = len(values)
    if n == 1:
        return values
    even = _fft(values[0::2])
    odd = _fft(values[1::2])
    out = [0j] * n
    for k in range(n // 2):
        t = complex(math.cos(-2 * math.pi * k / n),
                    math.sin(-2 * math.pi * k / n)) * odd[k]
        out[k] = even[k] + t
        out[k + n // 2] = even[k] - t
    return out


def band_energies(samples, bands: int):
    """samples: list of floats in [-1,1], len FFT_SIZE. Returns bands floats 0..1."""
    global _BAND_EDGES
    if _BAND_EDGES is None or _BAND_EDGES[0] != bands:
        lo, hi = math.log10(45), math.log10(8200)
        edges = []
        for i in range(bands + 1):
            freq = 10 ** (lo + (hi - lo) * i / bands)
            edges.append(clamp(int(freq * FFT_SIZE / SAMPLE_RATE), 1, FFT_SIZE // 2 - 1))
        _BAND_EDGES = (bands, edges)
    edges = _BAND_EDGES[1]
    windowed = [complex(samples[i] * (0.5 - 0.5 * math.cos(2 * math.pi * i / (FFT_SIZE - 1))), 0)
                for i in range(FFT_SIZE)]
    spectrum = _fft(windowed)
    mags = [abs(spectrum[i]) for i in range(FFT_SIZE // 2)]
    out = []
    for b in range(bands):
        seg = mags[edges[b]:max(edges[b] + 1, edges[b + 1])]
        peak = max(seg) if seg else 0.0
        out.append(clamp((math.log10(peak + 1.0) - 0.6) / 2.1, 0.0, 1.0))
    return out


class Spectrum:
    """Decodes the current file with ffmpeg and analyses it in step with playback."""

    def __init__(self, app):
        self.app = app
        self.bands = 56
        self.levels = [0.0] * self.bands
        self._proc = None
        self._thread = None
        self._generation = 0
        self._lock = threading.Lock()

    def start(self, path: str, pos: float):
        self.stop()
        if not shutil.which("ffmpeg"):
            return
        self._generation += 1
        gen = self._generation
        try:
            self._proc = subprocess.Popen(
                ["ffmpeg", "-v", "quiet", "-ss", f"{max(0.0, pos):.3f}", "-i", path,
                 "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "-"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except Exception:
            self._proc = None
            return
        self._thread = threading.Thread(target=self._run, args=(gen, pos), daemon=True)
        self._thread.start()

    def stop(self):
        self._generation += 1
        if self._proc:
            try:
                self._proc.kill()
            except Exception:
                pass
            self._proc = None
        with self._lock:
            self.levels = [0.0] * self.bands

    def _run(self, gen: int, start_pos: float):
        proc = self._proc
        if not proc or not proc.stdout:
            return
        chunk_bytes = FFT_SIZE * 2
        index = 0
        try:
            while gen == self._generation:
                raw = proc.stdout.read(chunk_bytes)
                if not raw or len(raw) < chunk_bytes:
                    break
                chunk_time = start_pos + index * FFT_SIZE / SAMPLE_RATE
                index += 1
                # Pace analysis to the playback clock (pause freezes the clock,
                # so this simply waits; a seek bumps the generation).
                while gen == self._generation and chunk_time > self.app.position() + 0.06:
                    if not self.app.playing:
                        break
                    time.sleep(0.01)
                if gen != self._generation:
                    break
                samples = [s / 32768.0 for s in struct.unpack(f"<{FFT_SIZE}h", raw)]
                levels = band_energies(samples, self.bands)
                with self._lock:
                    for i, v in enumerate(levels):
                        self.levels[i] = max(v, self.levels[i] * 0.72)
        except Exception:
            pass

    def snapshot(self, bands: int):
        with self._lock:
            src = list(self.levels)
        if bands == len(src):
            return src
        out = []
        for i in range(bands):
            pos = i * (len(src) - 1) / max(1, bands - 1)
            lo = int(pos)
            hi = min(lo + 1, len(src) - 1)
            out.append(src[lo] + (src[hi] - src[lo]) * (pos - lo))
        return out


# --------------------------------------------------------------------------- #
# Playback backends: mpv (preferred) / ffplay (fallback)
# --------------------------------------------------------------------------- #

class MpvPlayer:
    name = "mpv"

    def __init__(self):
        self.sock_path = str(data_dir() / f"mpv-{os.getpid()}.sock")
        self.proc = None
        self.sock = None
        self.props = {"time-pos": 0.0, "duration": 0.0, "pause": True,
                      "volume": 80.0, "eof-reached": False}
        self._lock = threading.Lock()

    def start(self) -> bool:
        data_dir().mkdir(parents=True, exist_ok=True)
        try:
            os.unlink(self.sock_path)
        except OSError:
            pass
        cmd = ["mpv", "--idle=yes", "--no-video", "--force-window=no",
               "--really-quiet", f"--input-ipc-server={self.sock_path}"]
        ao = os.environ.get("NOCTURNE_MPV_AO")
        if ao:
            cmd.append(f"--ao={ao}")
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
        except Exception:
            return False
        for _ in range(60):
            try:
                self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.sock.connect(self.sock_path)
                break
            except OSError:
                self.sock = None
                time.sleep(0.05)
        if not self.sock:
            return False
        threading.Thread(target=self._reader, daemon=True).start()
        for i, prop in enumerate(self.props):
            self._send(["observe_property", i + 1, prop])
        return True

    def _reader(self):
        buf = b""
        try:
            while True:
                data = self.sock.recv(65536)
                if not data:
                    break
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    try:
                        msg = json.loads(line)
                    except Exception:
                        continue
                    if msg.get("event") == "property-change":
                        with self._lock:
                            self.props[msg["name"]] = msg.get("data")
        except Exception:
            pass

    def _send(self, command):
        if not self.sock:
            return
        try:
            self.sock.sendall((json.dumps({"command": command}) + "\n").encode())
        except Exception:
            pass

    def load(self, path, pos=0.0):
        with self._lock:
            self.props["eof-reached"] = False
            self.props["time-pos"] = pos
        self._send(["loadfile", path, "replace", 0, f"start={pos}"])
        self._send(["set_property", "pause", False])

    def set_pause(self, paused: bool):
        self._send(["set_property", "pause", paused])

    def seek(self, pos: float):
        self._send(["seek", max(0.0, pos), "absolute"])

    def set_volume(self, vol: float):
        self._send(["set_property", "volume", clamp(vol, 0, 130)])

    def position(self) -> float:
        with self._lock:
            return float(self.props.get("time-pos") or 0.0)

    def duration(self) -> float:
        with self._lock:
            return float(self.props.get("duration") or 0.0)

    def ended(self) -> bool:
        with self._lock:
            return bool(self.props.get("eof-reached"))

    def quit(self):
        self._send(["quit"])
        if self.proc:
            try:
                self.proc.wait(timeout=2)
            except Exception:
                self.proc.kill()
        try:
            os.unlink(self.sock_path)
        except OSError:
            pass


class FfplayPlayer:
    name = "ffplay"

    def __init__(self):
        self.proc = None
        self.path = None
        self.volume = 80.0
        self._base_pos = 0.0
        self._started = None
        self._paused = True
        self._duration = 0.0

    def start(self) -> bool:
        return shutil.which("ffplay") is not None

    def _spawn(self, pos):
        self._kill()
        cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet",
               "-ss", f"{max(0.0, pos):.3f}", "-volume", str(int(self.volume)), self.path]
        ao = os.environ.get("NOCTURNE_FFPLAY_AO")
        if ao:
            cmd[1:1] = ["-af", "anullsrc=channel_layout=stereo:sample_rate=44100"] if ao == "null" else []
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
        except Exception:
            self.proc = None
        self._base_pos = pos
        self._started = time.monotonic()
        self._paused = False

    def _kill(self):
        if self.proc:
            try:
                self.proc.kill()
                self.proc.wait(timeout=2)
            except Exception:
                pass
            self.proc = None

    def load(self, path, pos=0.0):
        self.path = path
        self._spawn(pos)

    def set_pause(self, paused: bool):
        if not self.proc:
            return
        if paused and not self._paused:
            self._base_pos = self.position()
            try:
                self.proc.send_signal(signal.SIGSTOP)
            except Exception:
                pass
            self._paused = True
        elif not paused and self._paused:
            self._started = time.monotonic()
            try:
                self.proc.send_signal(signal.SIGCONT)
            except Exception:
                pass
            self._paused = False

    def seek(self, pos: float):
        if self.path:
            was_paused = self._paused
            self._spawn(pos)
            if was_paused:
                self.set_pause(True)

    def set_volume(self, vol: float):
        self.volume = clamp(vol, 0, 100)
        if self.path and self.proc:
            pos, was_paused = self.position(), self._paused
            self._spawn(pos)
            if was_paused:
                self.set_pause(True)

    def position(self) -> float:
        if self._paused or self._started is None:
            return self._base_pos
        return self._base_pos + (time.monotonic() - self._started)

    def duration(self) -> float:
        return self._duration

    def ended(self) -> bool:
        return self.proc is not None and self.proc.poll() is not None and not self._paused

    def quit(self):
        self._kill()


def make_player():
    forced = os.environ.get("NOCTURNE_PLAYER", "").lower()
    if forced == "ffplay" and shutil.which("ffplay"):
        return FfplayPlayer()
    if shutil.which("mpv"):
        player = MpvPlayer()
        if player.start():
            return player
    if shutil.which("ffplay"):
        return FfplayPlayer()
    return None


# --------------------------------------------------------------------------- #
# The app
# --------------------------------------------------------------------------- #

class App:
    def __init__(self, stdscr, initial_files):
        self.scr = stdscr
        self.running = True
        self.screen = "player"          # player | library | browser | theme | editor | mode | help
        self.prev_screen = "player"
        self.status = ""
        self.status_until = 0.0
        self.prompt = None              # {label, value, action}
        self.volume = 80.0
        self.playing = False
        self.lyrics_mode = "sync"       # sync | full
        self.current = -1               # index into library
        self.library = []
        self.lyrics = []                # parsed lines for current track
        self.lyrics_offset = 0.0
        self.fa_on = True               # Persian translation under lyrics
        self.fa_lines = []              # translation per lyric line
        self.fa_token = 0
        tr = load_json(data_dir() / "translations.json", {})
        self.tr_cache = tr.get("cache", {}) if isinstance(tr, dict) else {}
        self.tr_manual = tr.get("manual", {}) if isinstance(tr, dict) else {}
        self.cover_cache = {}
        self.theme_name = "GHOST"
        self.theme = dict(THEMES["GHOST"])
        self.lib_sel = 0
        self.comm_results = []
        self.comm_sel = 0
        self.comm_query = ""
        self.comm_loading = False
        self.browser_dir = Path.home() / "Music" \
            if (Path.home() / "Music").exists() else Path.home()
        self.browser_entries = []
        self.browser_sel = 0
        self.theme_sel = 0              # preset index or custom field focus
        self.theme_focus = "presets"    # presets | custom
        self.custom_sel = 0
        self.editor = None
        self.editor_mode_pref = "line"
        self.player = make_player()
        self.spectrum = Spectrum(self)
        self._ended_handled = False
        self._load_state()
        for f in initial_files:
            self.add_path(f, play=False)
        if self.library and self.current < 0:
            self.current = 0
            self._load_lyrics_for_current()
        self._loaded = False
        if initial_files and self.library:
            # Files passed on the command line start playing immediately.
            first = self.library[-1] if len(initial_files) == 1 else self.current_track()
            self.play_index(self.library.index(first))
        if not self.library:
            self.screen = "browser"
            self._refresh_browser(start=Path.home() / "Music"
                                  if (Path.home() / "Music").exists() else Path.home())
        self._init_colors()

    # -- state ------------------------------------------------------------- #
    def _load_state(self):
        cfg = load_json(config_dir() / "config.json", {})
        self.theme_name = cfg.get("theme_name", "GHOST")
        if self.theme_name in THEMES:
            self.theme = dict(THEMES[self.theme_name])
        if isinstance(cfg.get("theme"), dict) and code_to_theme(theme_to_code(cfg["theme"])):
            self.theme = cfg["theme"]
        self.volume = float(cfg.get("volume", 80))
        self.lyrics_mode = cfg.get("lyrics_mode", "sync")
        self.fa_on = cfg.get("fa_on", True)
        self.editor_mode_pref = cfg.get("editor_mode", "line")
        lib = load_json(data_dir() / "library.json", {"tracks": [], "current": -1})
        self.library = [t for t in lib.get("tracks", []) if t.get("path")]
        self.current = lib.get("current", -1)
        if not (0 <= self.current < len(self.library)):
            self.current = 0 if self.library else -1

    def _save_state(self):
        save_json(config_dir() / "config.json", {
            "theme_name": self.theme_name, "theme": self.theme,
            "volume": self.volume, "lyrics_mode": self.lyrics_mode, "fa_on": self.fa_on,
            "editor_mode": self.editor_mode_pref})
        save_json(data_dir() / "library.json",
                  {"tracks": self.library, "current": self.current})

    def say(self, msg: str, seconds: float = 3.5):
        self.status = fa_display(msg) if is_persian(msg) else msg
        self.status_until = time.monotonic() + seconds

    # -- colors ------------------------------------------------------------ #
    def _init_colors(self):
        curses.start_color()
        try:
            curses.use_default_colors()
        except curses.error:
            pass
        self._apply_theme_colors()

    def _color_slot(self, slot: int, rgb):
        """Define a curses color slot from rgb, or return a 256-palette index."""
        if curses.can_change_color() and curses.COLORS >= 256:
            try:
                curses.init_color(slot, int(rgb[0] / 255 * 1000),
                                  int(rgb[1] / 255 * 1000), int(rgb[2] / 255 * 1000))
                return slot
            except curses.error:
                pass
        # xterm 256 cube approximation
        def q(v):
            return clamp(round(v / 255 * 5), 0, 5)
        return 16 + 36 * q(rgb[0]) + 6 * q(rgb[1]) + q(rgb[2])

    def _apply_theme_colors(self):
        accent = hex_to_rgb(self.theme["accent"]) or (161, 201, 253)
        bg = hex_to_rgb(self.theme["bg"]) or (16, 18, 22)
        text = hex_to_rgb(self.theme["text"]) or (232, 230, 223)
        dim = blend(text, bg, 0.55)
        faint = blend(text, bg, 0.78)
        spec_low = blend(accent, bg, 0.72)
        spec_mid = blend(accent, bg, 0.38)
        palette = {"text": text, "accent": accent, "dim": dim, "faint": faint,
                   "spec_low": spec_low, "spec_mid": spec_mid, "bg": bg}
        self.pairs = {}
        slot = 16
        bg_idx = self._color_slot(slot, bg); slot += 1
        for name, rgb in palette.items():
            if name == "bg":
                continue
            idx = self._color_slot(slot, rgb); slot += 1
            try:
                curses.init_pair(slot, idx, bg_idx)
                self.pairs[name] = curses.color_pair(slot)
            except curses.error:
                self.pairs[name] = curses.A_NORMAL
        # selected row: bg text on accent
        try:
            curses.init_pair(slot, bg_idx, self._color_slot(slot + 1, accent))
            self.pairs["selected"] = curses.color_pair(slot)
        except curses.error:
            self.pairs["selected"] = curses.A_REVERSE
        # Each preset tile previews in its own accent color.
        self.preset_pairs = {}
        for i, name in enumerate(THEME_ORDER):
            rgb = hex_to_rgb(THEMES[name]["accent"]) or accent
            try:
                curses.init_pair(60 + i, self._color_slot(80 + i, rgb), bg_idx)
                self.preset_pairs[name] = curses.color_pair(60 + i)
            except curses.error:
                self.preset_pairs[name] = self.pairs.get("dim", curses.A_NORMAL)
        self.scr.bkgd(" ", self.pairs.get("text", curses.A_NORMAL))

    def attr(self, name, bold=False, dim_attr=False):
        a = self.pairs.get(name, curses.A_NORMAL)
        if bold:
            a |= curses.A_BOLD
        if dim_attr:
            a |= curses.A_DIM
        return a

    # -- drawing helpers --------------------------------------------------- #
    def put(self, y, x, text, attr=0, max_x=None):
        h, w = self.scr.getmaxyx()
        if y < 0 or y >= h or x >= w:
            return
        limit = (max_x if max_x is not None else w - 1) - x
        if limit <= 0:
            return
        try:
            self.scr.addnstr(y, max(0, x), text, limit, attr)
        except curses.error:
            pass

    def box(self, y, x, h, w, attr):
        if h < 2 or w < 2:
            return
        self.put(y, x, "┌" + "─" * (w - 2) + "┐", attr, x + w)
        for row in range(y + 1, y + h - 1):
            self.put(row, x, "│", attr)
            self.put(row, x + w - 1, "│", attr)
        self.put(y + h - 1, x, "└" + "─" * (w - 2) + "┘", attr, x + w)

    def header(self, title, right=""):
        h, w = self.scr.getmaxyx()
        self.put(0, 2, "· NOCTURNE", self.attr("accent", bold=True))
        if title:
            self.put(0, 14, title, self.attr("dim"))
        if right:
            self.put(0, w - len(right) - 3, right, self.attr("faint"))
        self.put(1, 2, "─" * (w - 4), self.attr("faint"))

    def footer(self, keys):
        h, w = self.scr.getmaxyx()
        if self.prompt:
            label = self.prompt["label"]
            self.put(h - 2, 2, label + " ", self.attr("accent", bold=True))
            self.put(h - 2, 2 + len(label) + 1, self.prompt["value"] + "█",
                     self.attr("text"), w - 2)
        elif self.status and time.monotonic() < self.status_until:
            self.put(h - 2, 2, self.status, self.attr("accent"), w - 2)
        self.put(h - 1, 2, keys, self.attr("faint"), w - 18)
        self.put(h - 1, w - 16, "made by Ghost", self.attr("faint"))

    # -- library ----------------------------------------------------------- #
    def add_path(self, path, play=False) -> bool:
        p = Path(path).expanduser()
        if p.is_dir():
            added = 0
            for f in sorted(p.rglob("*")):
                if f.is_file() and f.suffix.lower() in AUDIO_EXTS:
                    if self.add_path(str(f), play=False):
                        added += 1
            if added:
                self.say(f"added {added} tracks from {p.name}")
            return added > 0
        if not p.exists() or p.suffix.lower() not in AUDIO_EXTS:
            return False
        for i, t in enumerate(self.library):
            if Path(t["path"]).resolve() == p.resolve():
                if play:
                    self.play_index(i)
                return False
        track = probe_track(str(p))
        track["path"] = str(p.resolve())  # library must survive cwd changes
        self.library.append(track)
        if play:
            self.play_index(len(self.library) - 1)
        self._save_state()
        return True

    def current_track(self):
        if 0 <= self.current < len(self.library):
            return self.library[self.current]
        return None

    def lyrics_path(self, track) -> Path:
        return data_dir() / "lyrics" / f"{track_key(track['path'])}.lrc"

    def _load_lyrics_for_current(self):
        self.lyrics, self.lyrics_offset = [], 0.0
        track = self.current_track()
        if not track:
            return
        # A .lrc sitting next to the audio file wins if we have none stored.
        stored = self.lyrics_path(track)
        sibling = Path(track["path"]).with_suffix(".lrc")
        for candidate in (stored, sibling):
            try:
                if candidate.exists():
                    self.lyrics, self.lyrics_offset = parse_lrc(
                        candidate.read_text(encoding="utf-8", errors="ignore"))
                    break
            except Exception:
                pass
        self._refresh_translations()

    # -- playback ---------------------------------------------------------- #

    def position(self) -> float:
        if self.player:
            return self.player.position()
        return 0.0

    def duration(self) -> float:
        track = self.current_track()
        d = self.player.duration() if self.player else 0.0
        return d or (track.get("duration", 0.0) if track else 0.0)

    def play_index(self, index: int, pos: float = 0.0):
        if not (0 <= index < len(self.library)):
            return
        self.current = index
        self._ended_handled = False
        self._load_lyrics_for_current()
        track = self.current_track()
        self._loaded = True
        if self.player and track:
            self.player.load(track["path"], pos)
            self.player.set_volume(self.volume)
            self.playing = True
            self.spectrum.start(track["path"], pos)
        elif not self.player:
            self.say("no player found — install mpv (pacman -S mpv ffmpeg)")
        self._save_state()

    def toggle_pause(self):
        if not self.player or not self.current_track():
            return
        if not getattr(self, "_loaded", False):
            self.play_index(self.current)
            return
        if self.playing:
            self.player.set_pause(True)
            self.playing = False
        else:
            if self.player.ended():
                self.play_index(self.current)
                return
            self.player.set_pause(False)
            self.playing = True

    def seek(self, pos: float):
        track = self.current_track()
        if not self.player or not track:
            return
        pos = clamp(pos, 0.0, max(0.0, self.duration() - 0.2) if self.duration() else pos)
        self.player.seek(pos)
        self.spectrum.start(track["path"], pos)

    def next_track(self, step=1):
        if not self.library:
            return
        self.play_index((self.current + step) % len(self.library))

    def tick(self):
        if self.player and self.playing and self.player.ended() and not self._ended_handled:
            self._ended_handled = True
            if len(self.library) > 1:
                self.next_track(1)
            else:
                self.playing = False
                self.spectrum.stop()


    # -- player screen ----------------------------------------------------- #
    def _cover_lines(self, track, w, h):
        key = (track["path"], track.get("cover_image", ""), w, h, self.theme["charset"])
        if key not in self.cover_cache:
            self.cover_cache = {key: cover_ascii(track, w, h, self.theme["charset"])}
        return self.cover_cache[key]

    # -- Persian translation ---------------------------------------------- #
    def _save_translations(self):
        if len(self.tr_cache) > 800:
            for k in list(self.tr_cache)[:len(self.tr_cache) - 800]:
                del self.tr_cache[k]
        save_json(data_dir() / "translations.json",
                  {"cache": self.tr_cache, "manual": self.tr_manual})

    def fa_for(self, i):
        if not self.fa_on or not (0 <= i < len(self.lyrics)):
            return ""
        track = self.current_track()
        key = f"{track['path'] if track else ''}|{self.lyrics[i]['text']}"
        if key in self.tr_manual:
            return self.tr_manual[key]
        if i < len(self.fa_lines) and self.fa_lines[i]:
            return self.fa_lines[i]
        return self.tr_cache.get(self.lyrics[i]["text"], "")

    def _refresh_translations(self):
        self.fa_token += 1
        token = self.fa_token
        self.fa_lines = [self.tr_cache.get(ln["text"], "") for ln in self.lyrics]
        if not self.fa_on:
            return
        missing = [i for i, ln in enumerate(self.lyrics)
                   if ln["text"] and not is_persian(ln["text"])
                   and not self.fa_lines[i]]
        if not missing:
            return
        texts = [self.lyrics[i]["text"] for i in missing]

        def work():
            try:
                for start in range(0, len(texts), 16):
                    chunk = texts[start:start + 16]
                    out = translate_lines(chunk)
                    for text, fa in zip(chunk, out):
                        self.tr_cache[text] = fa
                    self._save_translations()
                    if token == self.fa_token:
                        self.fa_lines = [self.tr_cache.get(ln["text"], "")
                                         for ln in self.lyrics]
            except Exception:
                if token == self.fa_token:
                    self.say("ترجمه نشد — اینترنت رو چک کن  [f] خاموش")

        threading.Thread(target=work, daemon=True).start()

    def edit_translation_external(self, pos):
        idx = self._current_lyric_index(pos)
        if idx < 0 or idx >= len(self.lyrics):
            self.say("no current lyric line to translate")
            return
        track = self.current_track()
        key = f"{track['path'] if track else ''}|{self.lyrics[idx]['text']}"
        tmp = data_dir() / "translation-draft.txt"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(f"# {self.lyrics[idx]['text']}\n"
                       f"# معنی فارسی این خط رو بنویس، ذخیره کن (Ctrl+O, Ctrl+X)\n"
                       f"{self.fa_for(idx)}\n", encoding="utf-8")
        editor = os.environ.get("NOCTURNE_EDITOR") or \
            ("nano" if shutil.which("nano") else None)
        if not editor:
            self.say("nano not found — run: sudo pacman -S nano")
            return
        curses.endwin()
        try:
            subprocess.run([editor, str(tmp)])
        finally:
            self.scr.refresh()
            curses.curs_set(0)
        lines = [ln.strip() for ln in
                 tmp.read_text(encoding="utf-8", errors="ignore").splitlines()
                 if ln.strip() and not ln.strip().startswith("#")]
        if lines:
            self.tr_manual[key] = lines[0]
        else:
            self.tr_manual.pop(key, None)
        self._save_translations()
        self.say("translation saved")

    def _current_lyric_index(self, pos):
        idx = -1
        for i, ln in enumerate(self.lyrics):
            if ln["time"] is not None and pos >= ln["time"] + self.lyrics_offset:
                idx = i
            else:
                break
        return idx

    def _draw_synced_lyrics(self, y, x, w, pos):
        if not self.lyrics:
            self.put(y, x, "no lyrics yet", self.attr("faint"))
            self.put(y + 1, x, "[ e ] add + sync lyrics", self.attr("dim"))
            return
        idx = self._current_lyric_index(pos)
        blink = "█" if int(time.monotonic() * 2) % 2 == 0 else " "
        for row, i in enumerate((idx - 1, idx, idx + 1)):
            ly = y + row * 2
            if 0 <= i < len(self.lyrics):
                text = self.lyrics[i]["text"]
                if i == idx:
                    shown = self._typewriter_text(i, pos)
                    self.put(ly, x, "> ", self.attr("accent", bold=True))
                    self.put(ly, x + 2, shown, self.attr("text", bold=True), x + w - 2)
                    cx = x + 2 + min(len(shown), w - 5)
                    self.put(ly, cx, blink, self.attr("accent"))
                    if len(shown) < len(text):
                        self.put(ly, cx + 1, text[len(shown):],
                                 self.attr("faint"), x + w)
                else:
                    self.put(ly, x + 2, text, self.attr("faint"), x + w)
        fa = self.fa_for(idx)
        if fa:
            shown_fa = fa_display(fa)[:max(0, w - 2)]
            self.put(y + 3, x + 2 + max(0, w - 4 - len(shown_fa)), shown_fa,
                     self.attr("accent"), x + w)
        if idx < 0 and self.lyrics:
            first = self.lyrics[0]["time"] + self.lyrics_offset
            self.put(y + 2, x + 2, f"♪  lyrics start at {fmt_time(first)}", self.attr("dim"))

    def _typewriter_text(self, idx, pos) -> str:
        ln = self.lyrics[idx]
        start = ln["time"] + self.lyrics_offset
        words = ln.get("words") or []
        if words and all(w.get("time") is not None for w in words):
            shown = [w["w"] for w in words if pos >= w["time"] + self.lyrics_offset]
            return " ".join(shown)
        nxt = self.lyrics[idx + 1]["time"] + self.lyrics_offset \
            if idx + 1 < len(self.lyrics) else start + 4.0
        span = clamp(nxt - start, 0.8, 6.0)
        frac = clamp((pos - start) / span, 0.0, 1.0)
        # Type fast, then hold: most of the line lands in the first 70%.
        frac = clamp(frac / 0.7, 0.0, 1.0)
        return ln["text"][:int(len(ln["text"]) * frac)]

    def _draw_full_lyrics(self, y, x, w, h, pos):
        if not self.lyrics:
            self.put(y, x, "no lyrics yet — [ e ] add + sync", self.attr("faint"))
            return
        idx = max(0, self._current_lyric_index(pos))
        rows = []  # (lyric index, is_translation)
        for i in range(len(self.lyrics)):
            rows.append((i, False))
            if self.fa_for(i):
                rows.append((i, True))
        cur_row = next((r for r, (i, fa) in enumerate(rows)
                        if i == idx and not fa), 0)
        start = clamp(cur_row - h // 2, 0, max(0, len(rows) - h))
        for row in range(h):
            r = start + row
            if r >= len(rows):
                break
            i, is_fa = rows[r]
            if is_fa:
                shown_fa = fa_display(self.fa_for(i))[:max(0, w - 2)]
                self.put(y + row, x + 2 + max(0, w - 4 - len(shown_fa)),
                         shown_fa, self.attr("accent"), x + w)
            elif i == idx:
                self.put(y + row, x, "> ", self.attr("accent", bold=True))
                self.put(y + row, x + 2, self.lyrics[i]["text"],
                         self.attr("text", bold=True), x + w)
            else:
                self.put(y + row, x + 2, self.lyrics[i]["text"],
                         self.attr("faint"), x + w)

    def _draw_spectrum(self, y, x, w, rows):
        # One column every two cells: dotted ASCII columns, not a solid wall.
        cols = max(8, w // 2)
        levels = self.spectrum.snapshot(cols)
        if not self.playing:
            t = time.monotonic()
            levels = [max(l, 0.05 + 0.04 * math.sin(t * 1.3 + i * 0.35))
                      for i, l in enumerate(levels)]
        glow = self.theme.get("glow", 4)
        for col, level in enumerate(levels):
            height = level * rows
            for row in range(rows):
                cell = clamp(height - (rows - 1 - row), 0.0, 1.0)
                if cell <= 0.02:
                    continue
                if cell < 0.98:
                    ch = SPECTRUM_CHARS[clamp(int(cell * (len(SPECTRUM_CHARS) - 1)) + 1,
                                               1, len(SPECTRUM_CHARS) - 1)]
                else:
                    ch = "▓" if row > 0 else "█"
                frac = (rows - row) / rows
                if level > 0.82 and glow >= 3 and row < rows // 2:
                    a = self.attr("accent", bold=True)
                elif frac > 0.66:
                    a = self.attr("accent")
                elif frac > 0.33:
                    a = self.attr("spec_mid")
                else:
                    a = self.attr("spec_low")
                self.put(y + row, x + col * 2, ch, a)

    def draw_player(self):
        h, w = self.scr.getmaxyx()
        track = self.current_track()
        self.header("PLAYER", f"{self.theme_name} · vol {int(self.volume)}")
        if not track:
            self.put(h // 2 - 1, 4, "NOCTURNE", self.attr("text", bold=True))
            self.put(h // 2, 4, "no tracks yet — press [ o ] to add music",
                     self.attr("dim"))
            self.footer("[o] add music   [t] theme   [?] help   [q] quit")
            return
        pos, dur = self.position(), self.duration()
        spec_rows = 8 if h >= 40 else 6 if h >= 30 else 4
        bottom = h - 4 - spec_rows
        # cover
        cover_w = clamp(int(w * 0.34), 24, 56)
        cover_h = clamp(bottom - 4, 8, 34)
        self.box(2, 2, cover_h + 2, cover_w + 2, self.attr("faint"))
        for i, line in enumerate(self._cover_lines(track, cover_w, cover_h)):  # noqa
            self.put(3 + i, 3, line, self.attr("dim"), 3 + cover_w)
        # right panel
        rx = cover_w + 6
        rw = w - rx - 3
        self.put(3, rx, "· NOW PLAYING", self.attr("accent"))
        title = (track.get("title") or "untitled").upper()
        self.put(5, rx, title, self.attr("text", bold=True), rx + rw)
        if track.get("artist"):
            self.put(6, rx, track["artist"].upper(), self.attr("dim"), rx + rw)
        self.put(7, rx, "─" * min(rw, 34), self.attr("faint"))
        if self.lyrics_mode == "full":
            self._draw_full_lyrics(9, rx, rw, max(3, bottom - 9), pos)
        else:
            self._draw_synced_lyrics(9, rx, rw, pos)
            # up next
            ny = 16
            if ny < bottom - 1 and len(self.library) > 1:
                self.put(ny, rx, "UP NEXT", self.attr("faint"))
                for k in range(1, 4):
                    t = self.library[(self.current + k) % len(self.library)]
                    if ny + k >= bottom:
                        break
                    label = f"{k:02d}  {t.get('title', '')}"
                    if t.get("artist"):
                        label += f" — {t['artist']}"
                    self.put(ny + k, rx, label, self.attr("dim"), rx + rw)
        info_y = bottom - 3
        if info_y > 18:
            self.put(info_y, rx, f"TRACK {self.current + 1:02d} / {len(self.library):02d}"
                     f"   ·   {Path(track['path']).suffix.lstrip('.').upper()}"
                     f"   ·   {self.theme['charset']}", self.attr("faint"), rx + rw)
            self.put(info_y + 1, rx, Path(track["path"]).name,
                     self.attr("faint"), rx + rw)
        # spectrum + progress + controls
        self._draw_spectrum(bottom, 3, w - 6, spec_rows)
        py = bottom + spec_rows
        self.put(py, 2, fmt_time(pos), self.attr("dim"))
        bar_x, bar_w = 9, w - 18
        frac = clamp(pos / dur, 0, 1) if dur else 0
        filled = int(bar_w * frac)
        self.put(py, bar_x, "█" * filled, self.attr("accent"), bar_x + bar_w)
        self.put(py, bar_x + filled, "─" * (bar_w - filled),
                 self.attr("faint"), bar_x + bar_w)
        self.put(py, w - 8, fmt_time(dur), self.attr("dim"))
        state = "||" if self.playing else ">"
        controls = f"[ << ]   [ {state} ]   [ >> ]"
        self.put(py + 1, (w - len(controls)) // 2, controls,
                 self.attr("text", bold=True))
        mode = "SYNC" if self.lyrics_mode == "sync" else "FULL"
        self.footer(f"[space] play/pause  [←→] seek  [n/p] next/prev  "
                    f"[l] lyrics:{mode}  [f] FA:{'on' if self.fa_on else 'off'}  [e] sync editor  [o] library  [t] theme  [?] help  [q] quit")

    # -- library / browser ------------------------------------------------- #
    def _refresh_browser(self, start=None):
        if start is not None:
            self.browser_dir = Path(start).expanduser()
        entries = []
        try:
            children = sorted(self.browser_dir.iterdir(),
                              key=lambda p: (not p.is_dir(), p.name.lower()))
        except Exception:
            children = []
        for p in children:
            if p.name.startswith("."):
                continue
            if p.is_dir() or p.suffix.lower() in AUDIO_EXTS:
                entries.append(p)
        self.browser_entries = entries
        self.browser_sel = clamp(self.browser_sel, 0, max(0, len(entries) - 1))

    def draw_library(self):
        h, w = self.scr.getmaxyx()
        self.header("LIBRARY", f"{len(self.library)} tracks")
        if not self.library:
            self.put(4, 4, "empty — press [ a ] to add music", self.attr("dim"))
        rows = h - 7
        start = clamp(self.lib_sel - rows // 2, 0, max(0, len(self.library) - rows))
        for row in range(rows):
            i = start + row
            if i >= len(self.library):
                break
            t = self.library[i]
            marker = ">" if i == self.current else " "
            label = f"{marker} {i + 1:02d}  {t.get('title', '')}"
            if t.get("artist"):
                label += f" — {t['artist']}"
            a = self.attr("selected") if i == self.lib_sel else \
                self.attr("accent") if i == self.current else self.attr("text")
            self.put(3 + row, 3, label.ljust(w - 16), a, w - 12)
            self.put(3 + row, w - 10, fmt_time(t.get("duration", 0)), self.attr("faint"))
        self.footer("[enter] play  [a] add files  [d] remove  [c] set cover image  "
                    "[esc] player  [q] quit")

    # -- community lyrics database ---------------------------------------- #
    COMM_API = "https://nocturne-lyrics.yassin86-khafaje.workers.dev"

    def _comm_fetch(self, query):
        self.comm_loading = True
        def work():
            try:
                url = self.COMM_API + "/api/lyrics"
                if query:
                    url += "?q=" + urllib.parse.quote(query)
                req = urllib.request.Request(url, headers={"User-Agent": "NOCTURNE"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    data = json.loads(r.read().decode("utf-8"))
                self.comm_results = data.get("results", [])
                self.comm_sel = 0
                if not self.comm_results:
                    self.say("nothing found — sync it yourself, share with [G]")
            except Exception:
                self.say("database unreachable — check internet")
            finally:
                self.comm_loading = False
        threading.Thread(target=work, daemon=True).start()

    def open_community(self):
        self.screen = "community"
        track = self.current_track()
        self.comm_query = track.get("title", "") if track else ""
        self._comm_fetch(self.comm_query)

    def comm_apply(self):
        if not self.comm_results:
            return
        item = self.comm_results[self.comm_sel]
        track = self.current_track()
        if not track:
            self.say("first pick your song in the library [o]")
            return
        def work():
            try:
                req = urllib.request.Request(
                    f"{self.COMM_API}/api/lyrics/{item['id']}",
                    headers={"User-Agent": "NOCTURNE"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    data = json.loads(r.read().decode("utf-8"))
                path = self.lyrics_path(track)
                path.parent.mkdir(parents=True, exist_ok=True)
                backed_up = False
                if path.exists():
                    old = path.read_text(encoding="utf-8", errors="ignore")
                    if old.strip() and old != data["lrc"]:
                        # Never silently destroy lyrics the user synced
                        # themselves: keep the previous set next to the new.
                        path.with_suffix(".backup.lrc").write_text(
                            old, encoding="utf-8")
                        backed_up = True
                path.write_text(data["lrc"], encoding="utf-8")
                self._load_lyrics_for_current()
                self.screen = "player"
                self.say(f"lyrics attached: {data['title']}"
                         + (" (previous lyrics backed up)" if backed_up else ""))
            except Exception as e:
                self.say(f"could not fetch those lyrics ({type(e).__name__})")
        threading.Thread(target=work, daemon=True).start()

    def comm_share(self):
        track = self.current_track()
        if not track:
            self.say("no track selected")
            return
        timed = sum(1 for ln in self.lyrics if ln["time"] is not None)
        if timed < 3:
            self.say("sync at least 3 lines first [e]")
            return
        lrc = format_lrc(self.lyrics, self.lyrics_offset,
                         track.get("title", ""), track.get("artist", ""))
        def work():
            try:
                body = json.dumps({"title": track.get("title", ""),
                                   "artist": track.get("artist", ""),
                                   "lrc": lrc}).encode()
                req = urllib.request.Request(
                    self.COMM_API + "/api/lyrics", data=body, method="POST",
                    headers={"Content-Type": "application/json",
                             "User-Agent": "NOCTURNE"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    data = json.loads(r.read().decode("utf-8"))
                self.say("already in the database" if data.get("duplicate")
                         else "shared — others can use your lyrics now")
            except Exception:
                self.say("share failed — check internet")
        threading.Thread(target=work, daemon=True).start()

    def draw_community(self):
        h, w = self.scr.getmaxyx()
        self.header("COMMUNITY LYRICS", f"search: {self.comm_query or 'latest'}")
        track = self.current_track()
        self.put(3, 4, "enter attaches the lyrics to: " +
                 (track.get("title", "—") if track else "no track"),
                 self.attr("dim"), w - 4)
        if self.comm_loading:
            self.put(5, 4, "loading…", self.attr("dim"))
        elif not self.comm_results:
            self.put(5, 4, "nothing here yet — [ / ] search, or sync + share [G]",
                     self.attr("dim"))
        rows = h - 9
        start = clamp(self.comm_sel - rows // 2, 0,
                      max(0, len(self.comm_results) - rows))
        for row in range(rows):
            i = start + row
            if i >= len(self.comm_results):
                break
            x = self.comm_results[i]
            label = f"{x['title']}" + (f" — {x['artist']}" if x.get("artist") else "")
            a = self.attr("selected") if i == self.comm_sel else self.attr("text")
            self.put(5 + row, 3, label.ljust(w - 24), a, w - 20)
            self.put(5 + row, w - 18, f"{x['lines']} lines  ↓{x['downloads']}",
                     self.attr("faint"))
        self.footer("[enter] use these lyrics  [/] search  [a] latest  "
                    "[esc] player  [q] quit")

    def key_community(self, key):
        if key == 27:
            self.screen = "player"
        elif key == curses.KEY_DOWN:
            self.comm_sel = clamp(self.comm_sel + 1, 0,
                                  max(0, len(self.comm_results) - 1))
        elif key == curses.KEY_UP:
            self.comm_sel = clamp(self.comm_sel - 1, 0,
                                  max(0, len(self.comm_results) - 1))
        elif key in (curses.KEY_ENTER, 10, 13):
            self.comm_apply()
        elif key == ord("/"):
            self.ask("search community lyrics:", "comm_search", self.comm_query)
        elif key == ord("a"):
            self.comm_query = ""
            self._comm_fetch("")

    def draw_browser(self):
        h, w = self.scr.getmaxyx()
        self.header("ADD MUSIC", str(self.browser_dir))
        rows = h - 7
        start = clamp(self.browser_sel - rows // 2, 0,
                      max(0, len(self.browser_entries) - rows))
        if not self.browser_entries:
            self.put(4, 4, "no audio files here — [backspace] go up", self.attr("dim"))
        for row in range(rows):
            i = start + row
            if i >= len(self.browser_entries):
                break
            p = self.browser_entries[i]
            label = ("▸ " if p.is_dir() else "  ") + p.name + ("/" if p.is_dir() else "")
            a = self.attr("selected") if i == self.browser_sel else \
                self.attr("accent") if p.is_dir() else self.attr("text")
            self.put(3 + row, 3, label.ljust(w - 8), a, w - 4)
        self.footer("[enter] open/add+play  [a] add without playing  "
                    "[A] add whole folder  [backspace] up  [esc] back  [q] quit")


    # -- theme screen ------------------------------------------------------ #
    CUSTOM_FIELDS = ["accent", "bg", "text", "glow", "charset"]

    def _apply_preset(self, name):
        self.theme_name = name
        self.theme = dict(THEMES[name])
        self._apply_theme_colors()
        self.cover_cache = {}
        self._save_state()

    def _mark_custom(self):
        self.theme_name = "CUSTOM"
        self._apply_theme_colors()
        self.cover_cache = {}
        self._save_state()

    def draw_theme(self):
        h, w = self.scr.getmaxyx()
        self.header("THEME", "choose the night you want")
        # presets
        self.put(3, 3, "PRESETS", self.attr("faint"))
        tile_w = clamp((w * 2 // 3 - 8) // 3, 18, 30)
        for i, name in enumerate(THEME_ORDER):
            col, row = i % 3, i // 3
            x = 3 + col * (tile_w + 2)
            y = 5 + row * 8
            if y + 6 >= h - 6:
                break
            preset = THEMES[name]
            selected = (self.theme_focus == "presets" and i == self.theme_sel)
            border = self.attr("accent", bold=True) if selected else self.attr("faint")
            self.box(y, x, 6, tile_w, border)
            # mini spectrum in the preset's own accent (approx via current pairs
            # for the active theme, block height pattern for the rest)
            heights = [1, 2, 3, 2, 1, 2, 3, 3, 2, 1, 2, 3, 2, 1]
            for c in range(min(tile_w - 4, len(heights) * 1)):
                hh = heights[c % len(heights)]
                for r in range(hh):
                    ch = "█" if r == hh - 1 else "▓"
                    a = self.preset_pairs.get(name, self.attr("dim"))
                    self.put(y + 3 - r, x + 2 + c, ch, a)
            marker = "> " if name == self.theme_name else "  "
            self.put(y + 4, x + 2, marker + name,
                     self.attr("text", bold=True) if selected else self.attr("dim"),
                     x + tile_w - 1)
            self.put(y + 6, x + 2, preset["accent"],
                     self.attr("faint"), x + tile_w - 1)
        # custom panel
        cx = 3 + 3 * (tile_w + 2) + 2
        if cx < w - 26:
            self.put(3, cx, "· CUSTOM COLOR", self.attr("accent"))
            labels = {"accent": "ACCENT", "bg": "BACKGROUND", "text": "TEXT",
                      "glow": "GLOW", "charset": "CHARSET"}
            for i, field in enumerate(self.CUSTOM_FIELDS):
                y = 5 + i * 2
                focused = (self.theme_focus == "custom" and i == self.custom_sel)
                a = self.attr("text", bold=True) if focused else self.attr("dim")
                self.put(y, cx, ("> " if focused else "  ") + labels[field], a)
                if field in ("accent", "bg", "text"):
                    val = self.theme[field]
                    filled = 12
                    self.put(y, cx + 15, "█" * filled, self.attr("accent"))
                    self.put(y, cx + 15 + filled + 1, val, self.attr("faint"))
                elif field == "glow":
                    g = int(self.theme.get("glow", 4))
                    self.put(y, cx + 15, "█" * g + "─" * (10 - g), self.attr("accent"))
                    self.put(y, cx + 27, str(g), self.attr("faint"))
                else:
                    opts = "  ".join(f"[ {c} ]" if c == self.theme["charset"] else c
                                      for c in CHARSETS)
                    self.put(y, cx + 15, opts, self.attr("accent"), w - 3)
            self.put(16, cx, "[enter] edit hex   [←→] adjust", self.attr("faint"))
            self.put(17, cx, "[c] copy theme code", self.attr("faint"))
            self.put(18, cx, "[i] import theme code", self.attr("faint"))
        # live preview strip
        py = h - 9
        track = self.current_track()
        self.box(py, 2, 5, w - 4, self.attr("faint"))
        self.put(py + 1, 4, "· PREVIEW", self.attr("accent"))
        title = (track.get("title") if track else "MIDNIGHT SIGNAL").upper()
        self.put(py + 2, 4, title, self.attr("text", bold=True), w // 3)
        self._draw_spectrum(py + 1, w // 3, w - w // 3 - 6, 3)
        self.footer("[tab] presets/custom  [arrows] move  [enter] apply/edit  "
                    "[c] copy code  [i] import code  [esc] player  [q] quit")

    # -- lyrics editor ----------------------------------------------------- #
    def open_editor(self):
        track = self.current_track()
        if not track:
            self.say("add a track first")
            return
        self.screen = "mode"

    def start_editor(self, mode):
        self.editor_mode_pref = mode
        track = self.current_track()
        lines = copy.deepcopy(self.lyrics)
        if not lines:
            lines = []
        for ln in lines:
            if not ln.get("words"):
                ln["words"] = [{"w": w, "time": None} for w in ln["text"].split(" ")]
        self.editor = {"mode": mode, "lines": lines,
                       "offset": self.lyrics_offset,
                       "line": 0, "word": 0, "selected": 0,
                       "undo": [], "dirty": False}
        # Resume tapping at the first untimed line.
        for i, ln in enumerate(lines):
            if ln.get("time") is None:
                self.editor["line"] = i
                self.editor["selected"] = i
                break
        else:
            # Everything already timed: re-sync from the top, overwriting as you tap.
            self.editor["line"] = 0
            self.editor["selected"] = 0
        self.screen = "editor"
        self._save_state()
        if not lines:
            self.say("no lyrics yet — [E] write/paste in nano or [I] import .txt/.lrc")

    def editor_lines_from_text(self, text):
        if self.editor is None:
            return
        parsed, offset = parse_lrc(text)
        if parsed:
            lines = parsed
            self.editor["offset"] = offset
        else:
            lines = plain_to_lines(text)
        self.editor["lines"] = lines
        self.editor["line"] = 0
        self.editor["word"] = 0
        self.editor["selected"] = 0
        self.editor["undo"] = []
        self.editor["dirty"] = True
        self.say(f"loaded {len(lines)} lyric lines — press [P] to play, [space] to tap")

    def editor_tap(self):
        ed = self.editor
        if not ed or not ed["lines"]:
            return
        pos = self.position()
        i = ed["line"]
        if i >= len(ed["lines"]):
            self.say("all lines timed — [s] save, [[]/[]] fine-tune")
            return
        ln = ed["lines"][i]
        if ed["mode"] == "line":
            ed["undo"].append((i, None, ln.get("time")))
            ln["time"] = pos - ed["offset"]
            ed["line"] = min(i + 1, len(ed["lines"]))
            ed["selected"] = min(i, len(ed["lines"]) - 1)
        else:
            words = ln["words"]
            wi = ed["word"]
            if wi >= len(words):
                ed["line"] = min(i + 1, len(ed["lines"]))
                ed["word"] = 0
                return
            ed["undo"].append((i, wi, words[wi].get("time"), ln.get("time")))
            words[wi]["time"] = pos - ed["offset"]
            if wi == 0:
                ln["time"] = words[wi]["time"]
            wi += 1
            if wi >= len(words):
                ed["line"] = min(i + 1, len(ed["lines"]))
                ed["word"] = 0
                ed["selected"] = min(i, len(ed["lines"]) - 1)
            else:
                ed["word"] = wi
        ed["dirty"] = True

    def editor_undo(self):
        ed = self.editor
        if not ed or not ed["undo"]:
            return
        item = ed["undo"].pop()
        if len(item) == 3:
            i, _, prev = item
            ed["lines"][i]["time"] = prev
            ed["line"] = i
            ed["word"] = 0
        else:
            i, wi, prev_word, prev_line = item
            ed["lines"][i]["words"][wi]["time"] = prev_word
            ed["lines"][i]["time"] = prev_line
            ed["line"], ed["word"] = i, wi
        ed["selected"] = ed["line"]
        ed["dirty"] = True

    def editor_save(self):
        ed = self.editor
        track = self.current_track()
        if not ed or not track:
            return
        timed = [ln for ln in ed["lines"] if ln.get("time") is not None]
        if not timed:
            self.say("nothing timed yet — tap some lines first")
            return
        path = self.lyrics_path(track)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(format_lrc(ed["lines"], ed["offset"],
                                   track.get("title", ""), track.get("artist", "")),
                        encoding="utf-8")
        self.lyrics = copy.deepcopy(ed["lines"])
        self._refresh_translations()
        self.lyrics_offset = ed["offset"]
        ed["dirty"] = False
        self.say(f"saved {len(timed)} synced lines → {path.name}")

    def draw_mode_select(self):
        h, w = self.scr.getmaxyx()
        self.header("LYRICS SYNC EDITOR", "choose how to sync")
        track = self.current_track()
        if track:
            self.put(4, 4, (track.get("title") or "").upper(),
                     self.attr("text", bold=True), w - 4)
            if track.get("artist"):
                self.put(5, 4, track["artist"].upper(), self.attr("dim"))
        options = [
            ("LINE BY LINE", "tap once at the start of each line"),
            ("WORD BY WORD", "tap every word, karaoke-style"),
        ]
        for i, (name, desc) in enumerate(options):
            y = 8 + i * 5
            chosen = (self.editor_mode_pref == ("line" if i == 0 else "word"))
            self.box(y, 4, 4, clamp(w - 8, 30, 64),
                     self.attr("accent", bold=True) if chosen else self.attr("faint"))
            self.put(y + 1, 6, f"[ {i + 1} ]  {name}",
                     self.attr("text", bold=True))
            self.put(y + 2, 6, desc, self.attr("dim"))
        self.footer("[1] line by line   [2] word by word   [esc] player   [q] quit")

    def draw_editor(self):
        h, w = self.scr.getmaxyx()
        ed = self.editor
        track = self.current_track()
        mode_label = "LINE BY LINE" if ed["mode"] == "line" else "WORD BY WORD"
        self.header("LYRICS SYNC EDITOR", mode_label)
        if track:
            self.put(2, 3, (track.get("title") or "").upper(),
                     self.attr("text", bold=True), w - 30)
            self.put(2, w - 24, f"OFFSET {ed['offset']:+.2f}s", self.attr("dim"))
        pos = self.position()
        self.put(3, 3, f"{'▶' if self.playing else '||'} {fmt_time(pos)} / "
                       f"{fmt_time(self.duration())}", self.attr("accent"))
        if not ed["lines"]:
            self.put(6, 4, "no lyrics loaded for this track", self.attr("text", bold=True))
            self.put(8, 4, "[ E ]  write / paste lyrics in nano", self.attr("dim"))
            self.put(9, 4, "[ I ]  import a .txt or .lrc file", self.attr("dim"))
            self.footer("[E] editor  [I] import  [esc] player  [q] quit")
            return
        rows = h - 11
        focus = clamp(ed["line"], 0, len(ed["lines"]) - 1)
        start = clamp(focus - rows // 2, 0, max(0, len(ed["lines"]) - rows))
        for row in range(rows):
            i = start + row
            if i >= len(ed["lines"]):
                break
            ln = ed["lines"][i]
            t = ln.get("time")
            stamp = f"[{fmt_lrc_time(t + ed['offset'])}]" if t is not None else "[  --:--  ]"
            is_focus = (i == ed["line"])
            is_selected = (i == ed["selected"])
            marker = ">" if is_focus else ("·" if is_selected else " ")
            self.put(5 + row, 3, marker, self.attr("accent", bold=True))
            self.put(5 + row, 5, stamp,
                     self.attr("accent") if t is not None else self.attr("faint"))
            if is_focus and ed["mode"] == "word":
                x = 17
                for wi, word in enumerate(ln["words"]):
                    a = self.attr("text", bold=True) if wi == ed["word"] else \
                        self.attr("accent") if word.get("time") is not None else \
                        self.attr("faint")
                    self.put(5 + row, x, word["w"], a, w - 4)
                    x += len(word["w"]) + 1
                    if x >= w - 4:
                        break
                self.put(5 + row, min(x, w - 5), "█", self.attr("accent"))
            else:
                a = self.attr("text", bold=True) if is_focus else \
                    self.attr("dim") if t is not None else self.attr("faint")
                self.put(5 + row, 17, ln["text"], a, w - 4)
        # timeline strip
        ty = h - 6
        dur = self.duration() or 1
        self.put(ty, 3, "─" * (w - 6), self.attr("faint"))
        for ln in ed["lines"]:
            if ln.get("time") is not None:
                x = 3 + int((w - 6) * clamp((ln["time"] + ed["offset"]) / dur, 0, 1))
                self.put(ty, x, "▓", self.attr("spec_mid"))
        px = 3 + int((w - 6) * clamp(pos / dur, 0, 1))
        self.put(ty, px, "█", self.attr("accent", bold=True))
        tap_label = "[ TAP LINE   SPACE ]" if ed["mode"] == "line" else "[ TAP WORD   SPACE ]"
        self.put(h - 4, 3, tap_label, self.attr("accent", bold=True))
        self.put(h - 4, 28, "[P] play/pause  [←→] seek 5s  [↑↓] select line",
                 self.attr("dim"), w - 3)
        self.footer("[space] tap  [backspace] undo  [ [ ] ] ±0.10s line  "
                    "[, .] offset  [R] restart taps  [s] save LRC  [E] edit text  "
                    "[I] import  [esc] player")

    def draw_help(self):
        h, w = self.scr.getmaxyx()
        self.header("HELP", "NOCTURNE " + VERSION)
        lines = [
            ("PLAYER", ""),
            ("space", "play / pause"),
            ("← →", "seek ∓5s        shift+←→  ∓30s"),
            ("n / p", "next / previous track"),
            ("+ / -", "volume"),
            ("l", "lyrics: synced ⇄ full text"),
            ("f / F", "Persian translation on/off / edit it in nano"),
            ("e", "lyrics sync editor (line or word, your choice)"),
            ("o", "library / add music"),
            ("g / G", "community lyrics: browse+use / share yours"),
            ("t", "themes + custom colors"),
            ("", ""),
            ("EDITOR", ""),
            ("space", "tap line / word timing"),
            ("backspace", "undo last tap"),
            ("[ ]", "nudge selected line ∓0.10s"),
            (", .", "whole-lyrics offset ∓0.10s"),
            ("R", "clear timings, restart from 0:00"),
            ("s", "save .lrc (shared format with the iPhone version)"),
            ("E / I", "edit lyrics in nano (Ctrl+O, Ctrl+X) / import .txt or .lrc"),
            ("", ""),
            ("THEME", ""),
            ("tab", "presets ⇄ custom color"),
            ("c / i", "copy / import theme code"),
            ("", ""),
            ("q", "quit"),
        ]
        for i, (key, desc) in enumerate(lines):
            y = 3 + i
            if y >= h - 3:
                break
            if desc == "" and key:
                self.put(y, 4, key, self.attr("accent", bold=True))
            elif key:
                self.put(y, 6, key, self.attr("text", bold=True))
                self.put(y, 20, desc, self.attr("dim"), w - 4)
        self.footer("[esc] back   [q] quit")


    # -- prompts / clipboard / external editor ----------------------------- #
    def ask(self, label, action, initial=""):
        self.prompt = {"label": label, "value": initial, "action": action}

    def handle_prompt_key(self, key):
        if key in (27,):  # esc
            self.prompt = None
        elif key in (curses.KEY_ENTER, 10, 13):
            value, action = self.prompt["value"].strip(), self.prompt["action"]
            self.prompt = None
            self.run_prompt_action(action, value)
        elif key in (curses.KEY_BACKSPACE, 127, 8):
            self.prompt["value"] = self.prompt["value"][:-1]
        elif 32 <= key < 0x110000:
            try:
                self.prompt["value"] += chr(key)
            except (ValueError, OverflowError):
                pass

    def run_prompt_action(self, action, value):
        if action == "hex":
            field = self.CUSTOM_FIELDS[self.custom_sel]
            if hex_to_rgb(value) is None:
                self.say("not a color — use hex like #a1c9fd")
                return
            self.theme[field] = value if value.startswith("#") else "#" + value
            self._mark_custom()
            self.say(f"{field} → {self.theme[field]}")
        elif action == "import_theme":
            theme = code_to_theme(value)
            if theme:
                self.theme = theme
                self._mark_custom()
                self.say("theme imported")
            else:
                self.say("that theme code did not parse")
        elif action == "import_lyrics":
            p = Path(value).expanduser()
            if p.exists():
                self.editor_lines_from_text(p.read_text(encoding="utf-8", errors="ignore"))
            else:
                self.say(f"not found: {value}")
        elif action == "cover_image":
            p = Path(value).expanduser()
            track = self.library[self.lib_sel] if self.library else None
            if track and p.exists():
                track["cover_image"] = str(p)
                self.cover_cache = {}
                self._save_state()
                self.say("cover image set — ASCII updated")
            else:
                self.say(f"not found: {value}")
        elif action == "comm_search":
            self.comm_query = value
            self._comm_fetch(value)
        elif action == "add_path":
            if self.add_path(value, play=True):
                self.screen = "player"
            else:
                self.say(f"could not add: {value}")

    def copy_to_clipboard(self, text) -> bool:
        for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "-ib"]):
            if shutil.which(cmd[0]):
                try:
                    subprocess.run(cmd, input=text.encode(), timeout=3)
                    return True
                except Exception:
                    pass
        return False

    def edit_lyrics_external(self):
        if self.editor is None:
            return
        tmp = data_dir() / "lyrics-draft.txt"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        current = "\n".join(ln["text"] for ln in self.editor["lines"])
        tmp.write_text(current + ("\n" if current else
                       "# Paste the lyrics here, one line per row.\n"
                       "# Lines starting with # are ignored.\n"), encoding="utf-8")
        # Nano only: lyrics are paste-and-save, nobody should fight vim for that.
        # Never fall back to $EDITOR/vim silently — that traps people.
        # NOCTURNE_EDITOR is the explicit override if someone really wants another.
        editor = os.environ.get("NOCTURNE_EDITOR") or \
            ("nano" if shutil.which("nano") else None)
        if not editor:
            self.say("nano not found — run: sudo pacman -S nano  (or import a .txt with [I])")
            return
        curses.endwin()
        try:
            subprocess.run([editor, str(tmp)])
        finally:
            self.scr.refresh()
            curses.curs_set(0)
        self.editor_lines_from_text(tmp.read_text(encoding="utf-8", errors="ignore"))

    # -- input ------------------------------------------------------------- #
    def handle_key(self, key):
        if self.prompt:
            self.handle_prompt_key(key)
            return
        if key == ord("q") and self.screen != "editor":
            self.running = False
            return
        handler = {
            "player": self.key_player, "library": self.key_library,
            "browser": self.key_browser, "theme": self.key_theme,
            "mode": self.key_mode, "editor": self.key_editor,
            "community": self.key_community,
            "help": self.key_help,
        }.get(self.screen, self.key_player)
        handler(key)

    def key_help(self, key):
        if key in (27, ord("?")):
            self.screen = self.prev_screen
        elif key == ord("q"):
            self.running = False

    def _open_help(self):
        self.prev_screen = self.screen
        self.screen = "help"

    def key_player(self, key):
        if key == ord(" "):
            self.toggle_pause()
        elif key == curses.KEY_RIGHT:
            self.seek(self.position() + 5)
        elif key == curses.KEY_LEFT:
            self.seek(self.position() - 5)
        elif key == curses.KEY_SRIGHT:
            self.seek(self.position() + 30)
        elif key == curses.KEY_SLEFT:
            self.seek(self.position() - 30)
        elif key == ord("n"):
            self.next_track(1)
        elif key == ord("p"):
            self.next_track(-1)
        elif key in (ord("+"), ord("=")):
            self.volume = clamp(self.volume + 5, 0, 100)
            if self.player:
                self.player.set_volume(self.volume)
            self._save_state()
        elif key == ord("-"):
            self.volume = clamp(self.volume - 5, 0, 100)
            if self.player:
                self.player.set_volume(self.volume)
            self._save_state()
        elif key == ord("l"):
            self.lyrics_mode = "full" if self.lyrics_mode == "sync" else "sync"
            self._save_state()
        elif key == ord("f"):
            self.fa_on = not self.fa_on
            self._save_state()
            if self.fa_on:
                self._refresh_translations()
            self.say("ترجمه فارسی: " + ("روشن" if self.fa_on else "خاموش"))
        elif key == ord("F"):
            self.edit_translation_external(self.position())
        elif key == ord("e"):
            self.open_editor()
        elif key == ord("o"):
            self.lib_sel = max(0, self.current)
            self.screen = "library"
        elif key == ord("g"):
            self.open_community()
        elif key == ord("G"):
            self.comm_share()
        elif key == ord("t"):
            self.screen = "theme"
        elif key == ord("?"):
            self._open_help()

    def key_library(self, key):
        if key == 27:
            self.screen = "player"
        elif key == curses.KEY_DOWN:
            self.lib_sel = clamp(self.lib_sel + 1, 0, max(0, len(self.library) - 1))
        elif key == curses.KEY_UP:
            self.lib_sel = clamp(self.lib_sel - 1, 0, max(0, len(self.library) - 1))
        elif key in (curses.KEY_ENTER, 10, 13):
            if self.library:
                self.play_index(self.lib_sel)
                self.screen = "player"
        elif key == ord("a"):
            self._refresh_browser()
            self.screen = "browser"
        elif key == ord("d") and self.library:
            removed = self.library.pop(self.lib_sel)
            if self.current == self.lib_sel:
                self.current = clamp(self.current, 0, len(self.library) - 1) \
                    if self.library else -1
                self._load_lyrics_for_current()
            elif self.current > self.lib_sel:
                self.current -= 1
            self.lib_sel = clamp(self.lib_sel, 0, max(0, len(self.library) - 1))
            self._save_state()
            self.say(f"removed {removed.get('title', '')} (file untouched)")
        elif key == ord("c") and self.library:
            self.ask("cover image path:", "cover_image")
        elif key == ord("?"):
            self._open_help()

    def key_browser(self, key):
        if key == 27:
            self.screen = "library" if self.library else "player"
        elif key == curses.KEY_DOWN:
            self.browser_sel = clamp(self.browser_sel + 1, 0,
                                     max(0, len(self.browser_entries) - 1))
        elif key == curses.KEY_UP:
            self.browser_sel = clamp(self.browser_sel - 1, 0,
                                     max(0, len(self.browser_entries) - 1))
        elif key in (curses.KEY_BACKSPACE, 127, 8, curses.KEY_LEFT):
            parent = self.browser_dir.parent
            if parent != self.browser_dir:
                self.browser_sel = 0
                self._refresh_browser(parent)
        elif key in (curses.KEY_ENTER, 10, 13, curses.KEY_RIGHT):
            if not self.browser_entries:
                return
            p = self.browser_entries[self.browser_sel]
            if p.is_dir():
                self.browser_sel = 0
                self._refresh_browser(p)
            else:
                self.add_path(str(p), play=True)
                self.screen = "player"
        elif key == ord("a") and self.browser_entries:
            p = self.browser_entries[self.browser_sel]
            if p.is_file():
                self.add_path(str(p), play=False)
                self.say(f"added {p.name}")
        elif key == ord("A"):
            self.add_path(str(self.browser_dir), play=False)
        elif key == ord("?"):
            self._open_help()

    def key_theme(self, key):
        if key == 27:
            self.screen = "player"
        elif key == ord("\t"):
            self.theme_focus = "custom" if self.theme_focus == "presets" else "presets"
        elif self.theme_focus == "presets":
            if key == curses.KEY_RIGHT:
                self.theme_sel = clamp(self.theme_sel + 1, 0, len(THEME_ORDER) - 1)
            elif key == curses.KEY_LEFT:
                self.theme_sel = clamp(self.theme_sel - 1, 0, len(THEME_ORDER) - 1)
            elif key == curses.KEY_DOWN:
                self.theme_sel = clamp(self.theme_sel + 3, 0, len(THEME_ORDER) - 1)
            elif key == curses.KEY_UP:
                self.theme_sel = clamp(self.theme_sel - 3, 0, len(THEME_ORDER) - 1)
            elif key in (curses.KEY_ENTER, 10, 13, ord(" ")):
                self._apply_preset(THEME_ORDER[self.theme_sel])
                self.say(f"theme → {THEME_ORDER[self.theme_sel]}")
        else:
            if key == curses.KEY_DOWN:
                self.custom_sel = clamp(self.custom_sel + 1, 0, len(self.CUSTOM_FIELDS) - 1)
            elif key == curses.KEY_UP:
                self.custom_sel = clamp(self.custom_sel - 1, 0, len(self.CUSTOM_FIELDS) - 1)
            elif key in (curses.KEY_LEFT, curses.KEY_RIGHT):
                step = 1 if key == curses.KEY_RIGHT else -1
                field = self.CUSTOM_FIELDS[self.custom_sel]
                if field == "glow":
                    self.theme["glow"] = clamp(int(self.theme.get("glow", 4)) + step, 0, 10)
                    self._mark_custom()
                elif field == "charset":
                    names = list(CHARSETS)
                    i = (names.index(self.theme["charset"]) + step) % len(names)
                    self.theme["charset"] = names[i]
                    self._mark_custom()
                else:
                    rgb = hex_to_rgb(self.theme[field]) or (128, 128, 128)
                    rgb = tuple(clamp(c + step * 8, 0, 255) for c in rgb)
                    self.theme[field] = rgb_to_hex(rgb)
                    self._mark_custom()
            elif key in (curses.KEY_ENTER, 10, 13):
                field = self.CUSTOM_FIELDS[self.custom_sel]
                if field in ("accent", "bg", "text"):
                    self.ask(f"{field} hex (now {self.theme[field]}):", "hex")
        if key == ord("c"):
            code = theme_to_code(self.theme)
            (config_dir()).mkdir(parents=True, exist_ok=True)
            (config_dir() / "theme-code.txt").write_text(code + "\n", encoding="utf-8")
            if self.copy_to_clipboard(code):
                self.say("theme code copied — paste it into the iPhone version")
            else:
                self.say(f"theme code saved to {config_dir() / 'theme-code.txt'}")
        elif key == ord("i"):
            self.ask("paste theme code:", "import_theme")
        elif key == ord("?"):
            self._open_help()

    def key_mode(self, key):
        if key == 27:
            self.screen = "player"
        elif key == ord("1"):
            self.start_editor("line")
        elif key == ord("2"):
            self.start_editor("word")
        elif key == curses.KEY_UP or key == curses.KEY_DOWN:
            self.editor_mode_pref = "word" if self.editor_mode_pref == "line" else "line"
        elif key in (curses.KEY_ENTER, 10, 13):
            self.start_editor(self.editor_mode_pref)

    def key_editor(self, key):
        ed = self.editor
        if key == 27:
            if ed and ed["dirty"]:
                self.say("unsaved sync kept in memory — [e] then [s] to save it")
            self.screen = "player"
        elif key == ord("q"):
            self.running = False
        elif key == ord(" "):
            self.editor_tap()
        elif key in (curses.KEY_BACKSPACE, 127, 8):
            self.editor_undo()
        elif key == ord("P"):
            self.toggle_pause()
        elif key == curses.KEY_RIGHT:
            self.seek(self.position() + 5)
        elif key == curses.KEY_LEFT:
            self.seek(self.position() - 5)
        elif key == curses.KEY_DOWN and ed and ed["lines"]:
            ed["selected"] = clamp(ed["selected"] + 1, 0, len(ed["lines"]) - 1)
        elif key == curses.KEY_UP and ed and ed["lines"]:
            ed["selected"] = clamp(ed["selected"] - 1, 0, len(ed["lines"]) - 1)
        elif key in (ord("["), ord("]")) and ed and ed["lines"]:
            ln = ed["lines"][ed["selected"]]
            delta = 0.10 if key == ord("]") else -0.10
            if ln.get("time") is not None:
                ln["time"] += delta
                for w in ln["words"]:
                    if w.get("time") is not None:
                        w["time"] += delta
                ed["dirty"] = True
                self.say(f"line {ed['selected'] + 1} → "
                         f"{fmt_lrc_time(ln['time'] + ed['offset'])}")
        elif key in (ord(","), ord(".")) and ed:
            ed["offset"] += 0.10 if key == ord(".") else -0.10
            ed["dirty"] = True
            self.say(f"offset {ed['offset']:+.2f}s")
        elif key == ord("R") and ed:
            for ln in ed["lines"]:
                ln["time"] = None
                for w in ln["words"]:
                    w["time"] = None
            ed["line"], ed["word"], ed["selected"], ed["undo"] = 0, 0, 0, []
            ed["dirty"] = True
            self.seek(0)
            if not self.playing:
                self.toggle_pause()
            self.say("timings cleared — tap from the top")
        elif key == ord("s"):
            self.editor_save()
        elif key == ord("E"):
            self.edit_lyrics_external()
        elif key == ord("I"):
            self.ask("lyrics file (.txt/.lrc):", "import_lyrics")
        elif key == ord("m"):
            self.screen = "mode"
        elif key == ord("?"):
            self._open_help()

    # -- main loop --------------------------------------------------------- #
    def run(self):
        curses.curs_set(0)
        self.scr.keypad(True)
        self.scr.timeout(40)
        if self.player:
            self.player.set_volume(self.volume)
        draw = {"player": self.draw_player, "library": self.draw_library,
                "browser": self.draw_browser, "theme": self.draw_theme,
                "mode": self.draw_mode_select, "editor": self.draw_editor,
                "community": self.draw_community,
                "help": self.draw_help}
        try:
            while self.running:
                self.tick()
                self.scr.erase()
                try:
                    draw.get(self.screen, self.draw_player)()
                except curses.error:
                    pass
                self.scr.refresh()
                key = self.scr.getch()
                if key != -1:
                    if key == curses.KEY_RESIZE:
                        self.cover_cache = {}
                    else:
                        self.handle_key(key)
        finally:
            self.spectrum.stop()
            if self.player:
                self.player.quit()
            self._save_state()


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="nocturne",
        description="NOCTURNE — ASCII music player for the terminal. made by Ghost")
    parser.add_argument("files", nargs="*", help="audio files or folders to add")
    parser.add_argument("--version", action="version", version=f"NOCTURNE {VERSION}")
    args = parser.parse_args(argv)
    missing = [t for t in ("ffmpeg", "ffprobe") if not shutil.which(t)]
    if missing or not (shutil.which("mpv") or shutil.which("ffplay")):
        print("NOCTURNE needs ffmpeg and mpv. On Arch:")
        print("  sudo pacman -S python ffmpeg mpv")
        return 1
    files = [str(Path(f).expanduser()) for f in args.files]
    curses.wrapper(lambda scr: App(scr, files).run())
    return 0


if __name__ == "__main__":
    sys.exit(main())
