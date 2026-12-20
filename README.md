# TTS Reader Tool

> Forked from [`future-protag/tts-reader-local`](https://github.com/future-protag/tts-reader-local) with a modern **PySide6 floating glass pill HUD**, customizable controls & anchor modes, sentence navigation, and optional **local OpenAI-compatible TTS server** integration.

A local text-to-speech tool that reads text aloud. Two modes:

1. **Read selected text** — Select text in any window, press `Ctrl+Alt+R`, and hear it spoken
2. **OCR screen region** — Press `Ctrl+Alt+O`, drag a box over text on screen, and hear it read (works on images, games, non-selectable text)

Runs 100% offline. Uses **Kokoro** (high-quality) or **Piper** (lightweight, CPU), or connects to an already-running local TTS server (e.g. `http://127.0.0.1:8300`) to share GPU memory with zero extra VRAM.

Works on **Windows, macOS (Apple Silicon), and Linux** from a single script. The OS-specific bits — global hotkeys, the copy shortcut, OCR, and beeps — are handled per platform automatically.

## Controls

The default modifier is **Ctrl+Alt** on Windows/Linux and **Ctrl+Cmd (⌃⌘)** on macOS.
Every hotkey is configurable in `config.json` (see [Configuration](#configuration)).

| Key (Win/Linux) | Key (macOS) | What it does |
|-----|-----|-------------|
| `Ctrl+Alt+R` | `Ctrl+Cmd+R` | Read selected text aloud *(interrupts current/paused speech if active)* |
| `Ctrl+Alt+O` | `Ctrl+Cmd+O` | OCR a screen region, then read aloud *(interrupts current/paused speech)* |
| `Ctrl+Alt+P` | `Ctrl+Cmd+P` | Pause / Resume speech |
| `Ctrl+Alt+→` | `Ctrl+Cmd+→` | Speed up |
| `Ctrl+Alt+←` | `Ctrl+Cmd+←` | Slow down |
| `Ctrl+Alt+Q` | `Ctrl+Cmd+Q` | Quit |
| `Space` *(when pill is focused)* | `Space` *(when pill is focused)* | Pause / Resume (or Replay if **Keep Open** is on) |
| `Escape` | `Escape` | Stop speaking / dismiss pill |
| Tray icon | Tray icon | Right-click for voice picker and quit *(hidden when run with `--managed`)* |

## Floating Pill HUD

While speaking, a frameless translucent pill floats near your cursor (without stealing focus):

- **Playback & navigation:** Animated speaking indicator, **Prev / Play-Pause / Next** sentence buttons, live edge-faded scrolling text, subtle bottom progress bar, **Speed chip** (left-click faster, `Shift`+click slower, scroll wheel `±0.05×`), and **Close** button.
- **Drag anywhere** on the pill to reposition it (automatically clamped inside monitor bounds).
- **Right-click the pill** for live customization (all saved automatically to `config.json`):
  - **Voice** — Switch between Kokoro voices, auto-discovered local Piper (`.onnx`) voices, and server-backed Pocket TTS / Qwen3-TTS voices
  - **Transparency** — Toggle transparency and pick opacity (`100%`, `90%`, `80%`, `70%`, `60%`); pops in opaque and smoothly settles to your chosen opacity
  - **Show / Hide** — Individually toggle Equalizer, Prev Button, Play / Pause, Next Button, Live Text, Speed Chip, Close Button, and Progress Bar (pill width shrinks automatically when Live Text or buttons are hidden)
  - **Pill Anchor** — Choose how the pill positions itself:
    - **Default (near cursor):** Spawns near your mouse cursor each time
    - **Sticky (5s after move):** If you re-trigger reading within 5 seconds of dragging the pill, it stays where you moved it
    - **Anchored (last position):** Remembers where you last dragged it and always appears there
  - **Keep Open** — Keep the pill visible after reading finishes (press **Play** or **Spacebar** to replay, `Esc` or **Close** to dismiss)

## Setup — Desktop (GPU)

Uses Kokoro on an NVIDIA GPU with Python 3.12.

> **Why 3.12 and not newer?** As of June 2026 the `kokoro` and `misaki` packages still cap at Python 3.12 — 3.13+ won't install. Stay on 3.12. (If you ever truly need 3.13, the third-party `kokoro-onnx` package supports it, but that's an engine swap, not a drop-in.)

### 1. Install Python 3.12

If you don't have it yet:
```
py install 3.12
```

### 2. Install PyTorch with CUDA

```
py -3.12 -m pip install torch --index-url https://download.pytorch.org/whl/cu128
```

### 3. Install the other packages

```
py -3.12 -m pip install kokoro>=0.9.4 PySide6-Essentials soundfile sounddevice numpy pyperclip pyautogui pynput mss Pillow winocr winrt-Windows.Media.Control
```

### 4. Run it

Double-click `run_tts_reader.bat` (checks if another copy is already running before asking for Administrator privileges — useful if you launch it from a parent tray controller with `--managed`).

Or from a terminal:
```
py -3.12 tts_reader.py
```

The first run downloads the Kokoro voice model (~350 MB) automatically (unless you point `tts_server_url` at an already-running local TTS server).

## Setup — Laptop (CPU only)

Uses Piper, which runs on CPU without a GPU.

### 1. Install Python 3.12

```
py install 3.12
```

### 2. Install packages

```
py -3.12 -m pip install piper-tts PySide6-Essentials soundfile sounddevice numpy pyperclip pyautogui pynput mss Pillow winocr winrt-Windows.Media.Control
```

### 3. Edit the config

Open `config.json` (created automatically on first run) and change `tts_engine` to `"piper"`:
```json
{
    "tts_engine": "piper"
}
```

### 4. Run it

```
py -3.12 tts_reader.py
```

The first run downloads the Piper voice model (~60 MB) automatically.

## Setup — macOS (Apple Silicon)

On a Mac, Kokoro runs on the **CPU** (Apple's MPS GPU backend is actually slower for
this small model and shares the same unified RAM). Expect ~2 GB resident while running,
generating speech ~5× faster than realtime.

### 1. Install Python 3.12

The system Python (3.9) is too old. Either:
```
brew install python@3.12
```
or with [uv](https://docs.astral.sh/uv/):
```
uv python install 3.12
```

### 2. Create a venv and install packages

```
python3.12 -m venv .venv
./.venv/bin/python -m pip install -r requirements-macos.txt
```

### 3. Grant permissions

The first time you run it, macOS will prompt for permissions. Grant them to the app you
launch from (e.g. **Terminal**) in **System Settings → Privacy & Security**:

| Permission | Why |
|-----------|-----|
| **Accessibility** | Global hotkeys + simulating the copy shortcut |
| **Input Monitoring** | Detecting `Ctrl+Cmd+...` and `Escape` globally |
| **Screen Recording** | Capturing the screen region for OCR |

### 4. Run it

```
./run_tts_reader.command
```
(or `./.venv/bin/python tts_reader.py`)

The first run downloads the Kokoro voice model (~350 MB) and an English text-processing
model automatically.

**macOS notes:**
- The floating pill HUD, OCR overlay, and system tray icon all run on PySide6's main thread.
- OCR uses **Apple's Vision framework** (built in — no Tesseract needed).
- The copy hotkey simulates **⌘C** instead of Ctrl+C.

## Configuration

Per-PC settings are stored in `config.json` (in the same folder as the script). This file is created automatically on first run with default values. It is not tracked by git, so each PC keeps its own copy.

```json
{
    "tts_engine": "kokoro",
    "tts_server_url": "http://127.0.0.1:8300",
    "kokoro_voice": "af_heart",
    "kokoro_speed": 1.0,
    "kokoro_device": "cuda",
    "piper_model": "voices/en_US-lessac-high.onnx",
    "pause_other_media": true,
    "hotkey_read": "ctrl+alt+r",
    "hotkey_ocr": "ctrl+alt+o",
    "hotkey_pause": "ctrl+alt+p",
    "hotkey_speed_up": "ctrl+alt+right",
    "hotkey_speed_down": "ctrl+alt+left",
    "hotkey_quit": "ctrl+alt+q"
}
```

| Setting | What it does | Options |
|---------|-------------|---------|
| `tts_engine` | Fallback local TTS engine | `"kokoro"` (high quality) or `"piper"` (lightweight CPU) |
| `tts_server_url` | Optional OpenAI-compatible local `/v1/audio/speech` server (uses 0 extra VRAM when running; falls back to local engine automatically if offline) | Default: `"http://127.0.0.1:8300"`, or `""` to disable |
| `kokoro_voice` | Voice name | Kokoro voice ID (below), local Piper voice (e.g. `"jarvis"`), or server voice (`"pocket:alba"`, `"qwen:aiden"`) |
| `kokoro_speed` | Speech speed | `0.5` – `3.0` (`1.0` = normal) |
| `kokoro_device` | Compute device for local Kokoro | `"cuda"` (NVIDIA desktop), `"cpu"` (macOS / laptops), `"mps"` (Apple GPU, not recommended) |
| `piper_model` | Path to Piper voice file | Default: `voices/en_US-lessac-high.onnx` |
| `pause_other_media` | While reading, pause other apps' playing media (Spotify, videos…) and resume them when done. **Windows only** — no-op on macOS/Linux. | `true` (default) or `false` |
| `hotkey_*` | Global hotkey bindings | Combo string like `"ctrl+alt+r"`. Modifiers: `ctrl`, `alt`, `cmd` (⌘), `shift`. |
| `hud_*` | HUD transparency, anchor mode, Keep Open, and element visibility | Managed automatically via the pill's right-click menu |

### CLI Flags

| Flag | What it does |
|------|-------------|
| `--managed` | Hides the standalone tray icon (for launching inside a parent tray controller) and exits silently if another instance is already running |
| `--allow-duplicate` | Bypasses the Windows single-instance check |

### Kokoro voice names

The voice name format is: `{accent}{gender}_{name}`
- `a` = American, `b` = British
- `f` = female, `m` = male

Some examples:
- `af_heart` — American female (default, warm tone)
- `af_bella` — American female
- `am_adam` — American male
- `bf_emma` — British female
- `bm_george` — British male

Full list: https://huggingface.co/hexgrad/Kokoro-82M

## How it works

**Mode 1 (Read selected text):**
You select text in any window. When you press `Ctrl+Alt+R`, the tool copies the selected text (simulates `Ctrl+C`, or `⌘C` on macOS), sends it to the TTS engine, and plays the audio through your speakers while showing the floating pill HUD.

**Before speaking (both modes):** the text is tidied so it reads like a person would say it.
- Each list item or heading is spoken as its own line, with a short pause after it. Bullet markers (`-`, `•`, `1.`) are dropped.
- Sentences that a PDF or OCR wrapped across lines are joined back together.
- Numbers, units, times, and phone numbers are rewritten into words via `vendor/speech_text.py` (e.g. `-$42.10` → "minus $42.10", `3.10` → "3 point 1 0", `1.24 GW` → "1 point 2 4 gigawatts").
- File names, web addresses, emails, and version numbers are spoken with "dot" (`tts_reader.py` → "tts reader dot py", `Python 3.12` → "Python 3 point 12").

**Mode 2 (OCR screen region):**
When you press `Ctrl+Alt+O`, the screen dims and your cursor becomes a crosshair. Drag a rectangle over any text (even in images or games). When you release, the tool captures that region, runs OCR (Windows built-in OCR, Apple Vision on macOS, or Tesseract on Linux), and reads the result aloud.

## Troubleshooting

**"No text selected" error beep:**
Make sure text is actually selected (highlighted) before pressing `Ctrl+Alt+R`.

**Hotkeys don't work over elevated windows (Windows):**
Normal apps work without Administrator privileges. To trigger hotkeys while focused on an Administrator window (e.g. Task Manager or an elevated terminal), run via `run_tts_reader.bat` or an Administrator terminal.

**macOS: OCR captures a blank/black image:**
Grant the launching app **Screen Recording** permission in System Settings → Privacy & Security, then restart it.

**OCR gives wrong text:**
Windows OCR works best with clear, high-contrast text. Very small text or stylized game fonts may not OCR well.

**Kokoro fails to load:**
For English you normally don't need to do anything — Kokoro pulls in `espeak-ng` automatically via its `espeakng-loader` dependency. Only if Kokoro still fails to load, install espeak-ng manually from: https://github.com/espeak-ng/espeak-ng/releases.
