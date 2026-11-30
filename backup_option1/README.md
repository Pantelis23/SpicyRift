# SpicyRift (`MP3_player`)

Native Linux MP3 + synced-lyrics player inspired by **Spicy Lyrics**, built with a **KernRift** core (`krc 2.11.0`, `--emit=obj`) + embedded **ApexSans (`ARF1`)** typography and a thin, swappable C platform shim.

## Architecture (Option 1 -> Option 2 Stepping Stone)
- **`src/player_core.kr`** (KernRift): Infinite circular queue, Fisher-Yates shuffle, queue reorder/jump/remove, `.lrc` `[mm:ss.xx]` & auto-timed `.txt` lyrics parser, 16.16 fixed-point scroll easing, 8-theme Spicy-Lyrics ambient palette crossfader, and embedded ApexSans `ARF1` font blobs (`16/24/32 px`).
- **`src/platform.c`** (Thin C shim with 3 clean swappable seams):
  1. `decode_mp3_file()` (`libmpg123.so.0`) -> future `src/mp3_decoder.kr`
  2. PulseAudio output thread (`libpulse-simple.so.0`) -> future `src/audio_alsa.kr`
  3. X11 + OpenGL 2.1 GLSL fluid backdrop + ARF1 atlas -> future `src/x11_fb.kr`

## Build & Run
```bash
make
./spicy_player                 # loads all .mp3 + matching .lrc/.txt from ./tracks/
./spicy_player ~/Music/folder  # or pass any folder / .mp3 files directly
```

Put your `.mp3` files in `tracks/` matching the `.txt` names (e.g., `01_Bare_Metal.mp3` pairs automatically with `01_Bare_Metal.txt`, or `.lrc` for exact timestamps).

## Controls
| Input | Action |
|---|---|
| `Space` / Click `\|\|` | Play / Pause |
| `N` / `P` / Click `>>` `<<` | Next / Previous track (infinite circular loop) |
| `Left` / `Right` / Click progress bar | Seek `-5s` / `+5s` / jump to position |
| `Up` / `Down` | Volume `+5%` / `-5%` |
| `S` / Click `SHUF` | Toggle Fisher-Yates shuffle (keeps circular loop) |
| `Q` / `Tab` / Click `QUEUE` | Toggle Queue drawer |
| Click queue track | Jump immediately to track |
| Click `^` / `v` or `[` / `]` | Reorder tracks in the circular queue |
| Click any lyric line | Seek directly to that line |
| `Esc` | Quit |
