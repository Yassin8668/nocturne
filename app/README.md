# kernl — Yas

Glassmorphism music player inspired by Kernl screenshots: iPhone-feel frosted
glass mini-player + bottom nav, greeting home, Your DJ, playlist grid with 2x2
covers, Daily Mixes, playlist page, Apple Music-style word-by-word synced
lyrics (LRCLIB + NOCTURNE community lyrics + Persian translation), 7-band EQ,
queue, shuffle/repeat, stats/history.

- Local import: your own audio files (+ .lrc), stored in IndexedDB, offline.
- Spotify import: paste playlist link, metadata/list only (oEmbed + public
  embed list), matched against local files. No copyrighted audio downloading.
- Live: https://kernl-yas.yassin86-khafaje.workers.dev (Cloudflare Worker,
  redeploy with `python3 deploy.py` after regenerating worker.js)
- PWA: installable from browser. APK packaging after appearance approval.

made by Ghost

## v2 (2026-12-22)
Library tabs (Playlists/Albums/Artists/Downloads), Liked Songs, grid/list,
full Settings (Profile/Playback/Not interested/Audio/Appearance/
Customization with Liquid Glass Blur/Tint/Intensity sliders, accent, theme,
Save GPU), Features, sleep timer, crossfade, DJ from listening history.
Everything free, no Premium. Spotify import is server-side via Worker
`/api/spotify?id=` (metadata only, verified live with Best Of playlist:
24 tracks). No copyrighted audio downloading.

## v3 (2026-12-22) — Musixmatch-style sync editor
Lyrics tab → "🎤 Sync lyrics": paste plain lyrics, song plays, drag/tap the
glass bottom bar as each line starts; every line is stamped (undo/restart,
seek ±5s, play/pause). Save builds word-timestamped LRC, stored locally per
track, displayed Apple Music style with Persian translation; optional
"Save + share" posts to the NOCTURNE community lyrics DB. Also fixed
community search response shape ({results:[...]}).

## v4 (2026-12-22) — scroll fix + SVG icons
Yas reported he could not scroll on phone and asked to fix the emojis. Cause:
`overflow-x:hidden` on html+body (creates a scroll container / locks touch
scroll on mobile) plus the closed player sheet still covering the viewport.
Fix: `overflow-x:clip` on body only, `touch-action:pan-y`, closed sheet
`visibility:hidden` + `pointer-events:none`, dock pass-through, images no
longer capture touches. All emoji/glyph UI icons replaced with inline SVG
icons (nav, playback, library, settings, features, sync editor). SW cache
bumped to kernl-v4.

## v6 (2026-12-22) — sync editor timing fix
Yas: lyrics mismatched in the Musixmatch bar editor itself. Causes fixed:
stamp was recorded on pointerUP (every line late by the drag duration) —
now stamped at pointerDOWN, the exact tap moment; Start syncing now
restarts the song from 0 and plays (was stamping from wherever the song
happened to be); Space in the editor also toggled play/pause via the
global handler — editor now owns the keys; built LRC no longer re-sorts
lines by time (order = lyric order, stamps forced monotonic, stale
stamps after undo/seek cleared); word span capped across instrumental
gaps; no stamping while paused (tap resumes instead); undo/restart
resume playback; song ending no longer auto-advances mid-sync; stale
pasted lyrics from a previous track no longer prefill; exact mm:ss.cc
timestamps shown; instant line scroll. SW cache kernl-v6.

## v7 (2026-12-22) — renamed Nocturne
Yas: «اسم و به Nocturne تغییر بده و توی همون ریپوی nocturne همه تغییرات و
انجام بده و اپش و بساز. متوجهی که باید این ریپو ها پرایوت باشن دیگه مگه نه؟»
App renamed kernl → Nocturne everywhere visible (title, brand, manifest,
share, settings, about); internal storage keys kept so existing data survives.
Same live link. Source copied into nocturne repo under `app/`; NOTE the
GitHub repo Yassin8668/nocturne was PUBLIC — visibility must be changed to
private by Yas (no API tool here can do it) before pushing.
