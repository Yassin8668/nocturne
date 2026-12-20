#!/usr/bin/env python3
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import nocturne as n

failures = []

def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        failures.append(name)

# LRC parse + enhanced words + offset
lines, offset = n.parse_lrc(
    "[ti:Midnight Signal]\n[offset:+300]\n"
    "[00:41.20]we drive where the signal dies\n"
    "[00:45.80]<00:45.80>and <00:46.20>the <00:46.60>city\n")
check("lrc lines", len(lines) == 2)
check("lrc offset", abs(offset - 0.3) < 1e-9)
check("lrc plain words untimed", lines[0]["words"][0]["time"] is None)
check("lrc word times", lines[1]["words"][2]["w"] == "city"
      and abs(lines[1]["words"][2]["time"] - 46.6) < 1e-9)
check("lrc plain text rebuilt", lines[1]["text"] == "and the city")

# LRC format round-trip
out = n.format_lrc(lines, offset, "Midnight Signal", "Night Drive")
lines2, offset2 = n.parse_lrc(out)
check("lrc roundtrip", len(lines2) == 2 and abs(offset2 - 0.3) < 1e-9
      and lines2[1]["words"][1]["w"] == "the")

# Plain lyrics import
plain = n.plain_to_lines("# comment\nfirst line\n\nsecond line here\n")
check("plain lines", len(plain) == 2 and plain[1]["words"][2]["w"] == "here")

# Theme code round-trip + rejection
code = n.theme_to_code(n.THEMES["GHOST"])
theme = n.code_to_theme(code)
check("theme code", theme and theme["accent"] == "#a1c9fd")
check("theme code rejects junk", n.code_to_theme("NOCTURNE1:@@@") is None)
check("hex parse", n.hex_to_rgb("#a1c9fd") == (161, 201, 253)
      and n.hex_to_rgb("nope") is None)

# Spectrum: a 440 Hz sine lights up the band containing 440 Hz
samples = [0.8 * math.sin(2 * math.pi * 440 * i / n.SAMPLE_RATE)
           for i in range(n.FFT_SIZE)]
levels = n.band_energies(samples, 56)
peak = max(range(len(levels)), key=lambda i: levels[i])
check("fft peak band sane", 8 <= peak <= 30 and levels[peak] > 0.4)
silence = n.band_energies([0.0] * n.FFT_SIZE, 56)
check("fft silence low", max(silence) < 0.05)

# Generated cover + charset mapping
track = {"path": "/nonexistent/song.mp3", "title": "Midnight Signal"}
art = n.cover_ascii(track, 40, 18, "BLOCKS")
check("cover dims", len(art) == 18 and all(len(r) == 40 for r in art))
check("cover has glyphs", any(c not in " " for row in art for c in row))
art2 = n.cover_ascii(track, 40, 18, "DOTS")
check("cover charset switches", art != art2)

# Persian shaping for the terminal (presentation forms, visual RTL order)
check("fa shape salam", n.fa_display("سلام") == "\ufee1\ufefc\ufeb3")
check("fa shape word order", n.fa_display("سلام دنیا").split()[1] == "\ufee1\ufefc\ufeb3")
check("fa lam-alef", "\ufefc" in n.fa_display("سلام"))
check("fa zwnj", "\u200c" not in n.fa_display("می‌شود"))
check("is_persian", n.is_persian("سلام") and not n.is_persian("hello"))

print()
if failures:
    print(f"{len(failures)} FAILURES: {failures}")
    sys.exit(1)
print("all tests passed")
