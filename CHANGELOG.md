# Changelog

All notable changes to **SpicyRift** are documented in this file.

## [0.4.1] - 2026-12-21

### Changed
- `make apk` works without `keys/spicyrift.key`: it signs with krc's own key of this computer, and says that such an APK does not install over the published one. A key file that was named and is not there stays an error.
- The APK of a release is built and published with `make publish-apk TAG=<tag>`, which checks the key against `assets/apk-signing.sha256`.

## [0.4.0] - 2026-12-14

### Fixed
- **Saving lyrics:** a `.lrc` is written whole or not at all. A full disk or a crash leaves the old file, a read-only one is not replaced, and `COULD NOT SAVE THE .lrc FILE` says so. Saving keeps permissions, links and the file's other names, on Windows too. Lyrics from inside an MP3 do not replace a `.lrc` that has something else in it.
- **SYNC mode:** only the lines that were timed change. Word times move with their line, and tags and lines that are not shown stay as they were. Changes are saved before the track is left in any way: next, previous, the queue, its removal, its end, closing the player, a signal such as SIGTERM, the end of the X server, or logging off from Windows. If they cannot be saved, the player stays there once and says so. `Backspace` takes the time of the line back too. A saved `.lrc` is used right away instead of after a restart.
- **Queue:** removing a track no longer leaves another track's lyrics or path behind. A path that is too long is left out instead of being cut off, also in a folder. `×` on the last track stops it instead of starting it again.
- **Lyrics files:** the mark that some editors put at the start of a file is not shown as a line. On Android, `.flac` and `.opus` tracks find their lyrics.
- **Windows and the fat binary:** a track that cannot be loaded no longer plays or shows the one before it, and the queue shows how long a track is.
- **Windows on a small screen:** the window opens completely on the screen, smaller where 1120×720 does not fit, and its right and lower edge are no longer cut off.
- **Large screens:** a window of 3440×1440 or 4K is filled completely, on Linux and Windows.
- **Automatic lyrics sync:** tracks that were added later are synced too. Very long lyrics no longer overflow its buffers, and a `.lrc` that was made meanwhile is not overwritten. A track that could not be synced is not tried again at every change of the queue.
- **Android:** the window, the input queue and the activity are used under one lock, so that rotating or leaving the app no longer races with drawing. Commands from the notification and headset are not lost when several come at once.
- **Android:** rotating no longer makes the window change its size again and again on some phones.
- **Android:** a copy that you build under another package name has its own notification and no longer asks for the service of the installed SpicyRift.
- **Volume slider:** it is not drawn over the play and next buttons any more where the window is narrow, such as on a phone held upright with the queue open. It is hidden when there are fewer than 683 pixels beside the queue.
- **Narrow windows:** the title, the time and the fullscreen button no longer overlap the previous and next buttons. Opening the queue or changing the window while a slider is held ends the drag, instead of jumping to its end. Releasing another mouse button no longer ends it, and on Windows a drag goes on when the pointer leaves the window.
- **Linux sound:** a sound server that ends the connection or does not answer no longer freezes the window or uses up all open files, after which nothing could be saved.

### Changed
- **APK signing:** the APK is signed with your own key, `keys/spicyrift.key` or `SPICYRIFT_APK_KEY`, instead of one that everybody can read. **Android does not install it over version 0.3.0 (0.7.1-android): uninstall that one first.**
- **Smaller:** one scaled font and a smaller icon. The Android app is for ARM64 only and draws straight into the window's own memory: about half the memory on a phone with 2 GB (20.1 MB → 10.5 MB). The Windows player needs only `kernel32.dll` to start.

### Added
- **Android 5.1 to 7.1:** the app starts there and has sound, through `AudioTrack`, and headset and Bluetooth buttons work. The APK also has the v1 signature that those versions want.
- `make check` runs the player without its window and checks the queue, the lyrics, saving and the automatic sync.

## [0.3.0] - 2026-12-04

### Added
- **Android app** (`SpicyRift.apk`), written in KernRift without Java: background playback with a media notification and lock screen controls, headset and Bluetooth buttons, album art from the file, a wake lock, and pausing when another app plays or the headphones are pulled out.
- `.flac`, `.opus` and other formats on Android, through the phone's own decoders.
- Automatic lyrics sync on ARM64.

### Fixed
- A track that was moved or is missing no longer makes the player skip through the whole queue.

## [0.2.1] - 2026-12-03

### Fixed
- **Whisper model path resolution (`src/whisper_sync.kr`):** Resolves `models/whisper-tiny.en/` across `./` → `<exe_dir>/` (via `/proc/self/exe` on Linux) → `<parent_of_tracks_dir>/` (portable Linux + Windows fallback), fixing silent auto-sync failure when launched from a desktop shortcut or outside the project directory.
- **Linux `.desktop` launcher (`Makefile`):** Added `Path=<install_dir>` to `make install-desktop` so desktop-launched sessions start in the install directory.

## [0.2.0] - 2026-12-02

### Added
- **48-bar studio spectrum visualizer (`src/media_extras.kr`):** Native-rate parabolic-window Goertzel DSP across 48 logarithmic bands with smooth attack/decay and peak-hold caps. Switchable between lyrics and visualizer via the `VISUAL` / `LYRICS` pill or `V` hotkey.
- **ID3v2.3 / ID3v2.4 metadata & embedded lyrics:** Parses `TIT2` (title), `TPE1` (artist), and `USLT` (unsynchronized lyrics) directly from MP3 headers with UTF-8 / UTF-16 / Latin-1 decoding.
- **Native drag-and-drop:** Linux X11 `Xdnd` v5 (`XdndEnter`/`XdndPosition`/`XdndDrop`/`SelectionNotify` URI-list decoding) and Windows Win32 `WM_DROPFILES` (`DragAcceptFiles`/`DragQueryFileA`) to drop `.mp3` files or folders straight onto the window.
- **Queue management & Repeat-One:** Mouse-wheel scrolling in the queue drawer, per-row `×` remove button, and Repeat-One toggle (`REP 1` / `ALL` pill and `R` hotkey).
- **Persistent settings (`spicyrift.cfg`):** Automatically creates and saves `<exe_dir>/spicyrift.cfg` (volume, shuffle, repeat mode, visualizer toggle, last directory/track) across launches on both Linux and Windows.

## [0.1.1] - 2026-11-30

### Added
- **Fullscreen toggle (`F` / `F11` / bottom-right button):** Native borderless fullscreen on Windows (`SetWindowLongPtrA` + `MonitorFromWindow` + `SetWindowPos`) and EWMH `_NET_WM_STATE_FULLSCREEN` toggle on Linux X11/Wayland.
- **Click-and-drag sliders:** Added `ButtonRelease` and `MotionNotify` / `WM_MOUSEMOVE` drag handling on both Linux X11 and Windows Win32 for smooth click-hold scrubbing on the progress bar and live dragging on the volume slider.
- **Volume percentage readout:** Displayed directly to the right of the volume slider.
- **Total / Remaining time toggle:** Clicking the `M:SS / M:SS` time readout switches between total duration and remaining time (`M:SS / -M:SS`).
- **Geometric vector UI controls:** Replaced ASCII transport/queue glyphs with anti-aliased geometric icons — circular frosted Play/Pause pill (`▶` / `❚❚`), matching Prev/Next (`|◀` / `▶|`), glowing playhead dot, rounded Queue pill (`≡`), rounded Queue drawer cards, and geometric reorder arrows (`▲` / `▼`).

### Changed
- Cleaned up the bottom control bar by removing the duplicate bottom-right `QUEUE` label and moving the **Shuffle** toggle into the Queue drawer header (`SHUF` / `SHUF ON` pill).
- Clipped track title and time readout before the centered transport cluster so long titles never overlap buttons on narrow windows.

## [0.1.0] - 2026-11-30

### Added
- Initial public release of **SpicyRift**: 100% pure-KernRift cross-platform MP3 & word-synced karaoke lyrics player (zero C, zero `libc`, zero MSVC/MinGW, zero Python).
- Native builds for Linux x86_64 static ELF (`spicy_player`), Windows x86_64 PE32+ (`spicy_player.exe`), and universal Linux + Windows fat binary (`spicy_player.krbo`).
- Fixed-point Q1.28 MPEG-1 Layer III decoder (`src/mp3_decoder.kr`), ARGB software renderer (`src/fb_renderer.kr`), embedded ApexSans `ARF1` fonts, and embedded `32×32` app icon.
- Built-in pure-KernRift Whisper `tiny.en` AVX2 FMA forced aligner (`src/whisper_sync.kr`) for automatic `.txt` → Enhanced `.lrc` background syncing.
- Native OS integrations: Linux X11 + PulseAudio + D-Bus MPRIS2; Windows Win32 live resize + `winmm` `waveOut` + COM `ITaskbarList3` taskbar hover buttons.
