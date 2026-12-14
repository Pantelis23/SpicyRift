<p align="center">
  <img src="assets/icon.png" alt="SpicyRift" width="128" height="128" />
</p>

<h1 align="center">SpicyRift</h1>

<p align="center">
  <strong>100% pure-KernRift cross-platform MP3 &amp; word-synced karaoke lyrics player</strong><br/>
  Zero C · Zero <code>libc</code> · Zero MSVC/MinGW · Zero Python · Zero third-party libraries
</p>

---

**SpicyRift** is a vertically sovereign audio player for desktops and Android phones inspired by Spicy Lyrics, written entirely in [KernRift](https://github.com/Heniokhos-Systems/KernRift) (`krc 2.12.1`). From a single codebase it compiles natively into:

- **Linux x86_64 static ELF** (`spicy_player`, **`280 KiB`**, `ldd` → `not a dynamic executable`)
- **Windows x86_64 PE32+** (`spicy_player.exe`, **`276 KiB`**, zero MSVC/MinGW/external linker)
- **Universal fat binary** (`spicy_player.krbo`, **`392 KiB`** — single file containing both Linux and Windows slices, runnable via `kr`)
- **Android ARM64 app** (`SpicyRift.apk`, Android 5.1 and later, written without Java)

## Features

- **Pure fixed-point MPEG-1 Layer III decoder** (`Q1.28`, `60.8–75.0 dB` SNR vs `libmpg123`, `corr=1.000000`) with bit-reservoir-accurate seeking.
- **Zero-dependency software UI** (`1120×720` resizable ARGB framebuffer): tile-incremental fluid backdrop, frosted transport bar, retractable circular queue drawer, word-by-word karaoke lift & glow, embedded ApexSans `ARF1` (`16/24/32 px`) fonts, and embedded `32×32` app icon.
- **Built-in pure-KernRift Whisper `tiny.en` forced aligner (`src/whisper_sync.kr`)**: automatically detects any `.mp3` + `.txt` missing a `.lrc`, runs 80-bin Slaney Log-Mel + 4-layer Encoder + 4-layer Teacher-Forced Decoder with 8-wide AVX2 FMA (`vfmadd231ps`) + 8-head cross-attention DTW in a background thread, writes Enhanced LRC (`<mm:ss.xx>`), and hot-reloads the lyrics live.
- **Native OS integration without wrappers:**
  - **Linux:** Raw `AF_UNIX` X11 v11.0 double-buffered `Pixmap` + `CopyArea` + `_NET_WM_ICON`, raw `AF_UNIX` PulseAudio v13 audio, raw `AF_UNIX` D-Bus v1 MPRIS2 server (`org.mpris.MediaPlayer2.spicyrift`).
  - **Windows:** Dynamic Win32 (`user32`, `gdi32`, `winmm`, `ole32`, `kernel32`) via W^X SysV↔Win64 ABI thunks, live `WM_SIZE`/`WM_PAINT` `StretchDIBits` redraw, 4-buffer `waveOut` PCM ring, and COM `ITaskbarList3` taskbar hover thumbnail buttons (Prev / Play-Pause / Next).

## Architecture (`src/*.kr`)

| Module | Responsibility |
|---|---|
| `src/main.kr` | Linux x86_64 static ELF entry (`cli_argc`/`cli_argv`/`cli_envp`, `SYS_clone` threads, `getdents64` scanner, MP3 indexer, audio/sync/MPRIS threads) |
| `src/main_win.kr` | Windows x86_64 PE32+ entry (`GetCommandLineA`, `FindFirstFileA` scanner, `CreateThread` workers) |
| `src/main_fat.kr` | Unified compile-time-pruned (`get_target_os()`) entrypoint for `--targets=linux-x64,win-x64` `.krbo` fat binary |
| `src/player_core.kr` | Circular queue, Fisher-Yates shuffle, Enhanced LRC (`<mm:ss.xx>`) & `.txt` parser, 16.16 fixed-point scroll physics, 8-theme palette crossfader |
| `src/mp3_decoder.kr` + `src/mp3_tables.kr` | Q1.28 fixed-point MPEG-1 Layer III decoder |
| `src/fb_renderer.kr` | Software ARGB renderer: tile-incremental 2×2 fluid backdrop, inlined alpha rects, 1:1 native & 2×2 bilinear `ARF1` glyph blitter |
| `src/app_ui.kr` | Event loop, hit-testing, queue drawer animation, karaoke word-lift & glow, integer-to-ASCII formatting |
| `src/whisper_sync.kr` | Pure-KernRift Whisper `tiny.en` forced aligner (`model.safetensors` + `vocab.json`, AVX2 FMA `vfmadd231ps` matmul, cross-attention DTW → `.lrc`) |
| `src/x11_wire.kr` | Raw `AF_UNIX` X11 v11.0 client (`.Xauthority`, offscreen `Pixmap` + `CopyArea`, `_NET_WM_ICON`, keyboard/mouse/resize events) |
| `src/audio_pulse.kr` | Raw `AF_UNIX` PulseAudio Native Protocol v13 client (PipeWire-pulse compatible) |
| `src/dbus_mpris.kr` | Raw `AF_UNIX` D-Bus v1 binary wire MPRIS2 server (`EXTERNAL` SASL auth) |
| `src/win32_platform.kr` | Win32 window (`CS_OWNDC`, live `WM_SIZE`/`WM_PAINT` `StretchDIBits`), `winmm` `waveOut` 4-buffer ring, COM `ITaskbarList3` hover controls, W^X ABI bridge |
| `src/font_data_{16,24,32}.kr` + `src/icon_data.kr` | Embedded ApexSans `ARF1` bitmap fonts and `32×32` BGRA app icon |

The earlier C + OpenGL + shared-library prototype is preserved in [`backup_option1/`](backup_option1/) so all benchmark comparisons below can be reproduced directly.

## Build & Run

Requires `krc 2.12.1`.

```bash
# Linux x86_64 static ELF
make
./spicy_player                 # loads .mp3 + matching .lrc/.txt from ./tracks/
./spicy_player ~/Music/folder  # or pass any folder / .mp3 path

# Optional: register Linux desktop entry + Wayland/Plasma taskbar icon
make install-desktop

# Windows x86_64 PE32+ (.exe) — cross-compiled directly from Linux
make win

# Universal Linux + Windows fat binary (.krbo)
make fat
kr ./spicy_player.krbo         # Linux
kr-win-x64.exe spicy_player.krbo  # Windows

# Android APK, signed with your own key
make apk                                                # SPICYRIFT_APK_KEY=<file> names the key

# Tests of the player without its window (Linux x86_64)
make check
```

The APK is signed with `keys/spicyrift.key`, or the file in `SPICYRIFT_APK_KEY`; git ignores the folder `keys/`. Without `keys/spicyrift.key`, `make apk` signs with krc's own key of this computer (`~/.config/kernrift/apk-signing.key`). Keep a copy of the key: updates need the same one. Your own APK does not install over the published SpicyRift.

### Automatic Whisper Lyrics Sync (Optional)
Place HuggingFace `openai/whisper-tiny.en` (`model.safetensors` + `vocab.json`) in `models/whisper-tiny.en/`. Any `tracks/<name>.mp3` paired with a plain `tracks/<name>.txt` (no `.lrc` yet) is aligned automatically in the background and hot-reloaded on completion.

## Controls

| Input | Action |
|---|---|
| `Space` / Click `\|\|` / Media PlayPause / Taskbar Play-Pause | Play / Pause |
| `N` / `P` / Click `>>` `<<` / Media Next-Prev / Taskbar Next-Prev | Next / Previous track (circular loop) |
| `Left` / `Right` / Click or drag progress bar | Seek `-5s` / `+5s` / live scrub |
| `Up` / `Down` / Click or drag volume bar | Volume `+5%` / `-5%` / live drag |
| Click time readout (`M:SS / M:SS`) | Toggle Total vs Remaining (`-M:SS`) time |
| `F` / `F11` / Click bottom-right fullscreen icon | Toggle fullscreen |
| `S` / Click `SHUF` in Queue drawer | Toggle Fisher-Yates shuffle |
| `Q` / `Tab` / Click `QUEUE` pill | Toggle retractable Queue drawer |
| Click queue track | Jump immediately to track |
| Click `^` / `v` or `[` / `]` | Reorder tracks in the circular queue |
| Click any lyric line | Seek directly to that line |
| `L` (`Enter` tap / `Backspace` undo / `L` save) | Manual live `.lrc` tap-sync mode |
| `Esc` | Quit |

---

## Benchmarks

Measured with the first release, v0.1.0 (`krc 2.11.0`). The files of later versions have other sizes.

### Test Systems

| Host | CPU | RAM | OS / Display |
|---|---|---|---|
| **Linux Desktop** | AMD Ryzen 9 7900X (12C / 24T) | 32 GB | Linux `7.0.0-43-generic`, KDE Plasma (Wayland / XWayland) |
| **Windows Laptop** | Intel Core Ultra 9 275HX (24C / 24T) | 64 GB | Windows 11 Pro `10.0.26300` (DWM compositor) |

### 1. Full Pure-KernRift Version: Native Binaries vs Universal Fat Binary (`.krbo`)

Measured over a **5.0 s active playback window** after 2 s warmup (`1120×720` @ 60 FPS, `01_Bare_Metal.mp3` + synced karaoke lyrics, embedded icon + Whisper module + OS media controls):

| Metric | Linux Native ELF (`spicy_player`) | Linux Fat Binary (`kr spicy_player.krbo`) | Windows Native PE32+ (`spicy_player.exe`) | Windows Fat Binary (`kr-win-x64.exe spicy_player.krbo`) |
|---|---|---|---|---|
| **Binary size** | **`287.2 KiB`** (`294,128 B`) | `382.7 KiB` (`391,860 B`, 2 slices) | **`280.5 KiB`** (`287,232 B`) | `382.7 KiB` (`391,860 B`, 2 slices) |
| **Clean build time** | `55.1 ms` | `120 ms` (both OS slices) | **`54.0 ms`** | `120 ms` (both OS slices) |
| **CPU (1-core equiv.)** | **`19.6%`** | `19.8%` | `21.85%` | `25.25%` |
| **CPU (total system)** | **`0.82%`** | `0.83%` | `0.91%` | `1.05%` |
| **Resident RAM (`VmRSS` / WS)** | **`6.79 MiB`** | **`6.79 MiB`** | `19.00 MiB` | `19.00 MiB` |
| **Virtual / Private Memory** | `20.75 MiB` (`VmSize`) | `20.77 MiB` (`VmSize`) | `86.74 MiB` (Private Commit) | `86.77 MiB` (Private Commit) |
| **OS Threads** | **`3`** | **`3`** | `8` (3 app + 5 Win32/winmm pool) | `8` (3 app + 5 Win32/winmm pool) |

### 2. Linux Head-to-Head: Option 1 (`backup_option1/`, C + OpenGL) vs Pure KernRift

Measured on the Linux Desktop host (`1120×720`, `01_Bare_Metal.mp3`, active playback after warmup):

| Metric | Option 1 (C + GPU OpenGL) | Option 1 (C + CPU `llvmpipe`, `LIBGL_ALWAYS_SOFTWARE=1`) | Pure KernRift (`spicy_player`) |
|---|---|---|---|
| **Stack** | C + X11 + OpenGL + `mpg123` + Pulse + D-Bus | Same, LLVM JIT + AVX2 software GL | 100% Pure KernRift (zero C/libc) |
| **Dynamic `.so` deps (`ldd`)** | `10` direct (+ Mesa/LLVM/PipeWire/D-Bus) | `10` direct (+ LLVMpipe) | **`0`** (`not a dynamic executable`) |
| **Clean build time** | `372.8 ms` | `372.8 ms` | **`55.1 ms`** (6.8× faster) |
| **Resident RAM (`VmRSS`)** | `89.6 MiB` | `124.4 MiB` | **`6.79 MiB`** (18.3× lower vs CPU GL) |
| **Virtual Memory (`VmSize`)** | `1.58 GiB` | `3.98 GiB` | **`20.75 MiB`** (196× lower vs CPU GL) |
| **OS Threads** | `19` | `53` | **`3`** (17.7× fewer vs CPU GL) |
| **CPU Usage (1-core equiv.)** | **`1.3%`** (GPU-offloaded) | `78.0%` | **`19.6%`** (**4.0× less CPU than `llvmpipe`**) |

**Tradeoff summary:** Apples-to-apples on CPU (`LIBGL_ALWAYS_SOFTWARE=1`), pure scalar KernRift beats C + Mesa `llvmpipe` (LLVM JIT + AVX2 + 53 threads) by **4.0× lower CPU**, **18.3× lower RSS**, **196× smaller virtual address space**, and **17.7× fewer threads**, with zero shared libraries. Against hardware GPU OpenGL (`1.3%` CPU), the remaining `19.6%` CPU breaks down to ~7% fixed-point MP3 decoding + ~12.6% 60 FPS scalar CPU framebuffer rendering and X11 upload.

> **Why there is no Windows column for Option 1:** [`backup_option1/src/platform.c`](backup_option1/src/platform.c) is 1,420 lines of Linux-only C hard-wired to X11, GLX, `pthreads`, and `dlopen` of `libmpg123.so`, `libpulse-simple.so`, and `libdbus-1.so` — it cannot build on Windows without a full platform rewrite. The pure-KernRift version compiles from a single codebase directly to Linux ELF, Windows PE32+, and a universal `.krbo` fat binary in `54–120 ms` with zero C, zero MSVC/MinGW, and zero external SDKs.

## License

Apache License 2.0 (see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE)).
