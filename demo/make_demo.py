#!/usr/bin/env python3
"""Generate the NOCTURNE demo track: a slow night arpeggio + synced lyrics."""
import math
import struct
import subprocess
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
SR = 44100
CHORDS = [  # Am  F  C  G  (frequencies)
    [110.00, 220.00, 261.63, 329.63],
    [87.31, 174.61, 220.00, 261.63],
    [130.81, 196.00, 261.63, 329.63],
    [98.00, 196.00, 246.94, 293.66],
]
BAR = 4.0
TOTAL = BAR * len(CHORDS) * 2  # 32 seconds


def synth(path: Path):
    frames = []
    for i in range(int(SR * TOTAL)):
        t = i / SR
        bar = int(t // BAR) % len(CHORDS)
        chord = CHORDS[bar]
        step = int((t % BAR) / 0.5) % 8
        note = chord[1 + (step % 3)] * (2 if step >= 6 else 1)
        note_t = (t % 0.5)
        env = math.exp(-note_t * 5.0)
        v = 0.34 * env * math.sin(2 * math.pi * note * t)
        v += 0.16 * env * math.sin(2 * math.pi * note * 2 * t)
        v += 0.22 * math.sin(2 * math.pi * chord[0] * t)          # bass
        v += 0.05 * math.sin(2 * math.pi * chord[2] * t)          # pad
        fade = min(1.0, t / 1.5, max(0.0, (TOTAL - t) / 2.0))
        frames.append(struct.pack("<h", int(max(-1, min(1, v * fade)) * 32767)))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(b"".join(frames))


LYRICS = """[ti:Midnight Signal]
[ar:Night Drive]
[by:NOCTURNE]
[00:02.00]we drive where the signal dies
[00:06.00]and the city forgets our names
[00:10.00]cold blue light on empty roads
[00:14.00]no one waits and no one knows
[00:18.00]keep the engine low and slow
[00:22.00]let the dashboard ghosts glow
[00:26.00]if the morning finds us here
[00:30.00]we were never really near
"""


def main():
    wav = HERE / "midnight-signal.wav"
    mp3 = HERE / "Midnight Signal - Night Drive.mp3"
    cover = HERE / "cover.png"
    synth(wav)
    if not cover.exists():
        subprocess.run(["ffmpeg", "-v", "quiet", "-y", "-f", "lavfi",
                        "-i", "color=c=0x101216:s=800x800",
                        "-vf", "drawtext=text='N':fontcolor=0xa1c9fd:fontsize=420:"
                               "x=(w-text_w)/2:y=(h-text_h)/2",
                        "-frames:v", "1", str(cover)], check=False)
    cmd = ["ffmpeg", "-v", "quiet", "-y", "-i", str(wav)]
    if cover.exists():
        cmd += ["-i", str(cover), "-map", "0:a", "-map", "1:v",
                "-c:v", "mjpeg", "-disposition:v", "attached_pic"]
    cmd += ["-metadata", "title=Midnight Signal",
            "-metadata", "artist=Night Drive",
            "-codec:a", "libmp3lame", "-q:a", "3", str(mp3)]
    subprocess.run(cmd, check=True)
    (HERE / "Midnight Signal - Night Drive.lrc").write_text(LYRICS)
    wav.unlink(missing_ok=True)
    print(mp3)


if __name__ == "__main__":
    main()
