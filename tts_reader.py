"""
Text-to-Speech Reader Tool (Modern PySide6 HUD + AI Stack Integration)
======================================================================
Select text and press Ctrl+Alt+R to hear it read aloud.
Or press Ctrl+Alt+O to OCR a screen region and read it.
Press Ctrl+Alt+P to pause/resume speech.
Press Escape to stop speaking.

Uses your running Kokoro/Jarvis TTS server (http://127.0.0.1:8300) when
available (0 extra VRAM, instant startup) and falls back to local Kokoro/Piper
automatically if the server is offline.
"""

import io
import os
import re
import sys
import json
import time
import atexit
import asyncio
import logging
import warnings
import threading
import urllib.request
import urllib.error

IS_WINDOWS = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

# ---------------------------------------------------------------------------
# Single-instance guard (runs BEFORE heavy imports for instant feedback)
# ---------------------------------------------------------------------------
MUTEX_NAME = "Local\\AIStack_TTSReader_Mutex"
_mutex_handle = None


def acquire_single_instance_mutex():
    """Return True if we are the first instance, False if another copy is running."""
    global _mutex_handle
    if not IS_WINDOWS:
        return True
    import ctypes
    kernel32 = ctypes.windll.kernel32
    ERROR_ALREADY_EXISTS = 183
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        return True
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return False
    _mutex_handle = handle
    return True


def check_already_running():
    """Handle duplicate launch depending on CLI flags."""
    allow_dup = "--allow-duplicate" in sys.argv
    managed = "--managed" in sys.argv

    if acquire_single_instance_mutex():
        return

    if allow_dup:
        return

    if managed:
        print("[TTS Reader] Already running — exiting duplicate managed launch.")
        sys.exit(0)

    print("=" * 56)
    print("  [!] TTS Reader is already running")
    print("      (likely started automatically by AI Tray).")
    print("=" * 56)
    try:
        ans = input("  Start another copy anyway? [y/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        ans = ""
    if ans not in ("y", "yes"):
        print("  Exiting.")
        sys.exit(0)
    print("  Starting another copy...\n")


if __name__ == "__main__":
    check_already_running()

# ---------------------------------------------------------------------------
# Heavy imports (only after single-instance check passes)
# ---------------------------------------------------------------------------
warnings.filterwarnings("ignore", category=UserWarning, module="torch")
warnings.filterwarnings("ignore", category=FutureWarning, module="torch")
warnings.filterwarnings("ignore", category=UserWarning, module="huggingface_hub")
logging.getLogger("transformers").setLevel(logging.ERROR)

import numpy as np
import sounddevice as sd
import soundfile as sf
import pyperclip
import mss
from PIL import Image
from pynput import keyboard as pynput_keyboard

if IS_WINDOWS:
    import pyautogui

from PySide6.QtCore import Qt, QObject, Signal, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QPainter, QPixmap, QPolygon
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from hud_ui import ReadingHUD, RegionSelectorOverlay, DEFAULT_HUD_PREFS

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
try:
    from vendor.speech_text import normalize_for_speech
except Exception:
    def normalize_for_speech(text):
        return text


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.json")
ERROR_LOG = os.path.join(SCRIPT_DIR, "error_log.txt")

_DEFAULT_MOD = "ctrl+cmd" if IS_MAC else "ctrl+alt"

DEFAULTS = {
    "tts_engine": "kokoro",
    "tts_server_url": "http://127.0.0.1:8300",
    "kokoro_voice": "af_heart",
    "kokoro_speed": 1.0,
    "kokoro_device": "cuda" if IS_WINDOWS else "cpu",
    "piper_model": "voices/en_US-lessac-high.onnx",
    "hotkey_read": f"{_DEFAULT_MOD}+r",
    "hotkey_ocr": f"{_DEFAULT_MOD}+o",
    "hotkey_pause": f"{_DEFAULT_MOD}+p",
    "hotkey_speed_up": f"{_DEFAULT_MOD}+right",
    "hotkey_speed_down": f"{_DEFAULT_MOD}+left",
    "hotkey_quit": f"{_DEFAULT_MOD}+q",
    "pause_other_media": True,
    **DEFAULT_HUD_PREFS,
}


def load_config():
    if not os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(DEFAULTS, f, indent=4)
        return dict(DEFAULTS)

    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        user_config = json.load(f)

    cfg = dict(DEFAULTS)
    cfg.update(user_config)
    return cfg


_config = load_config()

TTS_ENGINE = _config["tts_engine"]
TTS_SERVER_URL = (_config.get("tts_server_url") or "").rstrip("/")
KOKORO_VOICE = _config["kokoro_voice"]
KOKORO_SPEED = float(_config["kokoro_speed"])
KOKORO_DEVICE = _config["kokoro_device"]
PIPER_MODEL = _config["piper_model"]
PAUSE_OTHER_MEDIA = bool(_config["pause_other_media"])

HOTKEY_READ = _config["hotkey_read"]
HOTKEY_OCR = _config["hotkey_ocr"]
HOTKEY_PAUSE = _config["hotkey_pause"]
HOTKEY_SPEED_UP = _config["hotkey_speed_up"]
HOTKEY_SPEED_DOWN = _config["hotkey_speed_down"]
HOTKEY_QUIT = _config["hotkey_quit"]

KOKORO_SAMPLE_RATE = 24000
OCR_LANGUAGE = "en"
SPEED_MIN = 0.5
SPEED_MAX = 3.0
SPEED_STEP = 0.05

_PIPER_QUALITY_RE = re.compile(r"-(?:x_low|low|medium|high)$", re.IGNORECASE)
_PIPER_LOCALE_RE = re.compile(r"^([a-z]{2}_[A-Z]{2})-")


def discover_piper_voices():
    """Scan voices/*.onnx and return ({voice_id: onnx_path}, [(display_name, voice_id), ...])."""
    voices_dir = os.path.join(SCRIPT_DIR, "voices")
    path_map = {}
    menu_entries = []
    seen_ids = set()
    if not os.path.isdir(voices_dir):
        return path_map, menu_entries
    for fname in sorted(os.listdir(voices_dir)):
        if not fname.lower().endswith(".onnx"):
            continue
        full_path = os.path.join(voices_dir, fname)
        stem = fname[:-5]
        m_loc = _PIPER_LOCALE_RE.match(stem)
        locale = m_loc.group(1) if m_loc else ""
        base = _PIPER_QUALITY_RE.sub("", _PIPER_LOCALE_RE.sub("", stem))
        vid = base.lower()
        if vid in seen_ids or not vid:
            vid = stem.lower()
        seen_ids.add(vid)
        path_map[vid] = full_path
        path_map[stem.lower()] = full_path
        pretty = base.replace("_", " ").replace("-", " ").title()
        label = f"{pretty} ({locale})" if locale else pretty
        menu_entries.append((label, vid))
    return path_map, menu_entries


def get_voice_catalog():
    """Return full voice catalog with Pocket TTS, Qwen3-TTS, Piper, and Kokoro voices."""
    catalog = {}
    catalog["Pocket TTS (CPU)"] = [
        ("Alba (Female)",    "pocket:alba"),
        ("Marius (Male)",    "pocket:marius"),
        ("Javert (Male)",    "pocket:javert"),
        ("Jean (Male)",      "pocket:jean"),
        ("Fantine (Female)", "pocket:fantine"),
        ("Cosette (Female)", "pocket:cosette"),
        ("Eponine (Female)", "pocket:eponine"),
        ("Azelma (Female)",  "pocket:azelma"),
    ]
    catalog["Qwen3-TTS 1.7B (Auto GPU)"] = [
        ("Aiden (US Male)",      "qwen:aiden"),
        ("Ryan (Dynamic Male)",  "qwen:ryan"),
        ("Vivian (Female)",      "qwen:vivian"),
        ("Serena (Female)",      "qwen:serena"),
        ("Dylan (Male)",         "qwen:dylan"),
        ("Eric (Male)",          "qwen:eric"),
    ]
    _, piper_entries = discover_piper_voices()
    if piper_entries:
        catalog["Piper (Local)"] = piper_entries
    catalog.update(KOKORO_VOICES)
    return catalog


KOKORO_VOICES = {
    "American Female": [
        ("Alloy",   "af_alloy"),
        ("Aoede",   "af_aoede"),
        ("Bella",   "af_bella"),
        ("Heart",   "af_heart"),
        ("Jessica", "af_jessica"),
        ("Kore",    "af_kore"),
        ("Nicole",  "af_nicole"),
        ("Nova",    "af_nova"),
        ("River",   "af_river"),
        ("Sarah",   "af_sarah"),
        ("Sky",     "af_sky"),
    ],
    "American Male": [
        ("Adam",    "am_adam"),
        ("Echo",    "am_echo"),
        ("Eric",    "am_eric"),
        ("Fenrir",  "am_fenrir"),
        ("Liam",    "am_liam"),
        ("Michael", "am_michael"),
        ("Onyx",    "am_onyx"),
        ("Puck",    "am_puck"),
        ("Santa",   "am_santa"),
    ],
    "British Female": [
        ("Alice",    "bf_alice"),
        ("Emma",     "bf_emma"),
        ("Isabella", "bf_isabella"),
        ("Lily",     "bf_lily"),
    ],
    "British Male": [
        ("Daniel", "bm_daniel"),
        ("Fable",  "bm_fable"),
        ("George", "bm_george"),
        ("Lewis",  "bm_lewis"),
    ],
}


# ---------------------------------------------------------------------------
# Global runtime state
# ---------------------------------------------------------------------------
is_speaking = False
is_paused = False
is_processing = False
current_speed = KOKORO_SPEED
current_voice = KOKORO_VOICE
hud_prefs = {k: _config.get(k, v) for k, v in DEFAULT_HUD_PREFS.items()}
_config_mtime = os.path.getmtime(CONFIG_PATH) if os.path.exists(CONFIG_PATH) else 0.0
_local_kokoro_pipelines = {}
_local_piper_voices = {}
_skip_delta = 0          # -1 for prev sentence, +1 for next sentence
_skip_lock = threading.Lock()
_speech_gen = 0
_speech_gen_lock = threading.Lock()
_active_speech_thread = None
_ui_bridge = None
_last_spoken_text = ""


def log(message):
    timestamp = time.strftime("%H:%M:%S")
    print(f"[{timestamp}] {message}", flush=True)


def write_error_log(error):
    import traceback
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(ERROR_LOG, "a", encoding="utf-8") as f:
        f.write(f"{timestamp} | {error}\n")
        f.write(traceback.format_exc() + "\n")


def save_preferences():
    global _config_mtime
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        cfg["kokoro_voice"] = current_voice
        cfg["kokoro_speed"] = current_speed
        cfg.update(hud_prefs)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=4)
        _config_mtime = os.path.getmtime(CONFIG_PATH)
    except Exception:
        pass


def sync_external_config(hud=None):
    """Reload voice/speed if ai-tray updated config.json externally."""
    global current_voice, current_speed, _config_mtime
    try:
        mtime = os.path.getmtime(CONFIG_PATH)
        if mtime <= _config_mtime:
            return
        _config_mtime = mtime
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        new_voice = cfg.get("kokoro_voice", current_voice)
        if new_voice != current_voice:
            current_voice = new_voice
            log(f"Voice synced from config: {current_voice}")
            if hud is not None:
                hud.set_voice(current_voice)
        new_speed = float(cfg.get("kokoro_speed", current_speed))
        if abs(new_speed - current_speed) >= 0.01:
            current_speed = new_speed
            if hud is not None:
                hud.set_speed(current_speed)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Pause other apps' media while speaking (Windows)
# ---------------------------------------------------------------------------
_paused_app_ids = []
_MediaManager = None
_media_pause_ready = None
_PLAYING_STATUS = 4


def _ensure_media_manager():
    global _MediaManager, _media_pause_ready
    if _media_pause_ready is not None:
        return _media_pause_ready
    if not (IS_WINDOWS and PAUSE_OTHER_MEDIA):
        _media_pause_ready = False
        return False
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as _MM,
        )
        _MediaManager = _MM
        _media_pause_ready = True
    except Exception:
        _media_pause_ready = False
    return _media_pause_ready


async def _pause_playing_sessions():
    mgr = await _MediaManager.request_async()
    paused = []
    for session in mgr.get_sessions():
        try:
            if int(session.get_playback_info().playback_status) == _PLAYING_STATUS:
                if await session.try_pause_async():
                    paused.append(session.source_app_user_model_id)
        except Exception:
            pass
    return paused


async def _resume_sessions(app_ids):
    wanted = set(app_ids)
    mgr = await _MediaManager.request_async()
    for session in mgr.get_sessions():
        try:
            if session.source_app_user_model_id in wanted:
                await session.try_play_async()
        except Exception:
            pass


def pause_other_media():
    global _paused_app_ids
    if not _ensure_media_manager():
        return
    try:
        _paused_app_ids = asyncio.run(_pause_playing_sessions())
        if _paused_app_ids:
            log(f"Paused other media: {', '.join(_paused_app_ids)}")
    except Exception as e:
        log(f"Could not pause other media: {e}")
        _paused_app_ids = []


def resume_other_media():
    global _paused_app_ids
    if not _paused_app_ids:
        return
    to_resume, _paused_app_ids = _paused_app_ids, []
    try:
        asyncio.run(_resume_sessions(to_resume))
        log(f"Resumed other media: {', '.join(to_resume)}")
    except Exception as e:
        log(f"Could not resume other media: {e}")


atexit.register(resume_other_media)


# ---------------------------------------------------------------------------
# Global hotkeys & synthetic copy
# ---------------------------------------------------------------------------
_pynput_hotkeys = None
_kb_controller = None


def _controller():
    global _kb_controller
    if _kb_controller is None:
        _kb_controller = pynput_keyboard.Controller()
    return _kb_controller


def _combo_to_pynput(combo):
    specials = {"ctrl", "alt", "shift", "cmd", "right", "left", "up", "down",
                "esc", "space", "enter", "tab"}
    return "+".join(f"<{p}>" if p in specials else p for p in combo.split("+"))


def _pretty_combo(combo):
    names = {"ctrl": "Ctrl", "alt": "Alt", "cmd": "Cmd", "shift": "Shift",
             "right": "Right", "left": "Left", "up": "Up", "down": "Down",
             "space": "Space", "enter": "Enter", "tab": "Tab", "esc": "Esc"}
    return "+".join(names.get(p, p.upper()) for p in combo.split("+"))


def register_hotkeys(specs, esc_callback):
    global _pynput_hotkeys
    mapping = {_combo_to_pynput(combo): cb for combo, cb in specs}
    mapping["<esc>"] = lambda: esc_callback()
    _pynput_hotkeys = pynput_keyboard.GlobalHotKeys(mapping)
    _pynput_hotkeys.start()


def unregister_hotkeys():
    if _pynput_hotkeys is not None:
        try:
            _pynput_hotkeys.stop()
        except Exception:
            pass


def release_modifiers():
    mods = [pynput_keyboard.Key.ctrl, pynput_keyboard.Key.alt, pynput_keyboard.Key.shift]
    if IS_MAC:
        mods.append(pynput_keyboard.Key.cmd)
    for k in mods:
        try:
            _controller().release(k)
        except Exception:
            pass


def send_copy():
    if IS_WINDOWS:
        pyautogui.hotkey("ctrl", "c")
    else:
        mod = pynput_keyboard.Key.cmd if IS_MAC else pynput_keyboard.Key.ctrl
        c = _controller()
        with c.pressed(mod):
            c.press("c")
            c.release("c")


# ---------------------------------------------------------------------------
# Sound feedback
# ---------------------------------------------------------------------------
def _refresh_audio_devices():
    try:
        sd._terminate()
    except Exception:
        pass
    try:
        sd._initialize()
    except Exception:
        pass


def _tone(freq, ms, volume=0.16):
    try:
        sr = 44100
        n = int(sr * ms / 1000.0)
        if n <= 0:
            return
        t = np.arange(n, dtype=np.float32) / sr
        wave = (volume * np.sin(2.0 * np.pi * freq * t)).astype(np.float32)
        fade = min(int(sr * 0.005), n // 2)
        if fade > 0:
            env = np.ones(n, dtype=np.float32)
            env[:fade] = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            env[-fade:] = np.linspace(1.0, 0.0, fade, dtype=np.float32)
            wave *= env
        try:
            sd.play(wave, sr, blocking=True)
            sd.wait()
        except Exception:
            _refresh_audio_devices()
            sd.play(wave, sr, blocking=True)
            sd.wait()
    except Exception:
        pass


def _beep_sequence(notes):
    def _run():
        for freq, ms in notes:
            _tone(freq, ms)
            time.sleep(0.02)
    threading.Thread(target=_run, daemon=True).start()


def play_start_sound():
    _beep_sequence([(880, 65), (1100, 65)])

def play_done_sound():
    _beep_sequence([(1200, 45)])

def play_stop_sound():
    _beep_sequence([(900, 65), (600, 65)])

def play_error_sound():
    _beep_sequence([(200, 90), (200, 90)])

def play_ocr_ready_sound():
    _beep_sequence([(700, 45), (900, 45), (1100, 45)])


# ---------------------------------------------------------------------------
# Text cleanup & sentence splitting
# ---------------------------------------------------------------------------
_BULLET_MARKER = re.compile(r"^(?:[-–•·▪◦‣*]|\d{1,2}[.)])\s+")
_WRAP_WORDS = {
    "a", "an", "the", "and", "or", "but", "nor", "of", "to", "in", "on", "at", "by",
    "for", "from", "with", "into", "onto", "than", "that", "which", "who", "whose",
    "is", "are", "was", "were", "be", "been", "has", "have", "had", "as", "if",
    "its", "their", "our", "your", "his", "her", "this", "these", "those", "such",
}


def clean_text_for_speech(text):
    """Clean up line structure (joining wrapped PDF/OCR prose blocks,
    stripping bullet markers, and preserving natural pauses)."""
    pause_punctuation = ".!?;:,"

    blocks, current = [], []
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped:
            current.append(stripped)
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)

    spoken_blocks = []
    for block in blocks:
        has_markers = any(_BULLET_MARKER.match(line) for line in block)
        lines = [_BULLET_MARKER.sub("", line) for line in block]
        lines = [line for line in lines if line]
        if not lines:
            continue
        continues = [
            bool(nxt)
            and line[-1] not in ".!?"
            and (nxt[:1].islower() or line.split()[-1].lower() in _WRAP_WORDS)
            for line, nxt in zip(lines, lines[1:] + [""])
        ]
        is_prose = not has_markers and any(continues)

        out = ""
        for line, cont in zip(lines, continues):
            out += line
            if is_prose or cont:
                out += " "
            else:
                if line[-1] not in pause_punctuation:
                    out += "."
                out += "\n"
        out = out.strip()
        if is_prose and out[-1] not in pause_punctuation:
            out += "."
        spoken_blocks.append(out)

    return "\n\n".join(spoken_blocks)


def split_sentences(text):
    """Split cleaned text into natural spoken sentences."""
    raw = re.split(r'(?<=[.!?])\s+|\n\n+', text)
    sentences = []
    for s in raw:
        s = s.strip()
        if not s:
            continue
        # Break unusually long sentences (> 260 chars) on semicolons/commas
        if len(s) > 260:
            sub = re.split(r'(?<=[,;:])\s+', s)
            buf = ""
            for part in sub:
                if len(buf) + len(part) > 220 and buf:
                    sentences.append(buf.strip())
                    buf = part
                else:
                    buf = (buf + " " + part).strip()
            if buf:
                sentences.append(buf)
        else:
            sentences.append(s)
    return sentences if sentences else [text.strip()]


# ---------------------------------------------------------------------------
# WSOLA time-stretch (for Piper voices when speed != 1.0)
# ---------------------------------------------------------------------------
def time_stretch_wsola(audio, rate, sample_rate):
    if abs(rate - 1.0) < 0.01 or len(audio) < 1024:
        return audio
    window_size = int(sample_rate * 0.05)
    window_size += window_size % 2
    seek_size = int(sample_rate * 0.015)
    hop_out = window_size // 2
    hop_in = max(1, int(hop_out * rate))
    hann = np.hanning(window_size).astype(np.float32)

    output_len = int(len(audio) / rate) + window_size
    output = np.zeros(output_len, dtype=np.float32)
    norm = np.zeros(output_len, dtype=np.float32)

    in_pos = 0
    out_pos = 0
    while in_pos + window_size < len(audio) and out_pos + window_size < output_len:
        best_pos = in_pos
        if out_pos > 0:
            s_start = max(0, in_pos - seek_size)
            s_end = min(len(audio) - window_size, in_pos + seek_size)
            if s_end > s_start:
                ref = output[out_pos:out_pos + window_size]
                search_audio = audio[s_start:s_end + window_size]
                if len(search_audio) >= len(ref):
                    corr = np.correlate(search_audio, ref, mode="valid")
                    best_pos = s_start + int(np.argmax(corr))
        frame = audio[best_pos:best_pos + window_size] * hann
        output[out_pos:out_pos + window_size] += frame
        norm[out_pos:out_pos + window_size] += hann
        in_pos += hop_in
        out_pos += hop_out

    mask = norm > 1e-8
    output[mask] /= norm[mask]
    nonzero = np.flatnonzero(mask)
    return output[:nonzero[-1] + 1] if len(nonzero) > 0 else output[:0]


# ---------------------------------------------------------------------------
# TTS Synthesis (AI-Tray server first, lazy local fallback)
# ---------------------------------------------------------------------------
def server_is_alive():
    if not TTS_SERVER_URL:
        return False
    try:
        req = urllib.request.Request(f"{TTS_SERVER_URL}/health", method="GET")
        with urllib.request.urlopen(req, timeout=0.35) as resp:
            return resp.status == 200
    except Exception:
        return False


def synthesize_via_server(sentence, voice, speed):
    """Call the running Kokoro/Piper bridge on 127.0.0.1:8300."""
    payload = json.dumps({
        "model": "kokoro",
        "voice": voice,
        "input": sentence,
        "speed": speed,
        "response_format": "wav",
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{TTS_SERVER_URL}/v1/audio/speech",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        wav_bytes = resp.read()
    audio, sr = sf.read(io.BytesIO(wav_bytes), dtype="float32")
    if audio.ndim > 1:
        audio = audio[:, 0]
    piper_map, _ = discover_piper_voices()
    v_low = voice.lower()
    needs_wsola = (
        v_low in piper_map
        or v_low.startswith("pocket:")
        or v_low.startswith("qwen:")
    )
    if needs_wsola and abs(speed - 1.0) >= 0.01:
        audio = time_stretch_wsola(audio, speed, sr)
    return audio, int(sr)


def synthesize_local(sentence, voice, speed):
    """Fallback local inference when kokoro_server.py is not running."""
    piper_map, _ = discover_piper_voices()
    if voice.lower() in piper_map or TTS_ENGINE == "piper":
        model_path = piper_map.get(voice.lower(), os.path.join(SCRIPT_DIR, PIPER_MODEL))
        if model_path not in _local_piper_voices:
            log(f"Loading local Piper voice: {model_path}")
            from piper.voice import PiperVoice
            _local_piper_voices[model_path] = PiperVoice.load(model_path)
        pv = _local_piper_voices[model_path]
        sr = pv.config.sample_rate
        chunks = [
            np.frombuffer(c.audio_int16_bytes, dtype=np.int16).astype(np.float32) / 32768.0
            for c in pv.synthesize(sentence)
        ]
        audio = np.concatenate(chunks) if chunks else np.zeros(1, dtype=np.float32)
        if abs(speed - 1.0) >= 0.01:
            audio = time_stretch_wsola(audio, speed, sr)
        return audio, int(sr)

    lang = voice[0] if len(voice) >= 2 and voice[1] in ("f", "m") else "a"
    if lang not in _local_kokoro_pipelines:
        log(f"Server offline — loading local Kokoro pipeline (lang='{lang}', device='{KOKORO_DEVICE}')...")
        from kokoro import KPipeline
        _local_kokoro_pipelines[lang] = KPipeline(
            lang_code=lang, repo_id="hexgrad/Kokoro-82M", device=KOKORO_DEVICE
        )
    pipe = _local_kokoro_pipelines[lang]
    chunks = []
    for _, _, a in pipe(sentence, voice=voice, speed=speed):
        if hasattr(a, "numpy"):
            a = a.numpy()
        chunks.append(a)
    audio = np.concatenate(chunks) if chunks else np.zeros(1, dtype=np.float32)
    return audio, KOKORO_SAMPLE_RATE


def synthesize_sentence(sentence, voice, speed, use_server):
    if use_server:
        try:
            return synthesize_via_server(sentence, voice, speed)
        except Exception as e:
            log(f"Server request failed ({e}); falling back to local engine.")
    return synthesize_local(sentence, voice, speed)


# ---------------------------------------------------------------------------
# Audio playback with sentence navigation & pause
# ---------------------------------------------------------------------------
class StopSpeaking(Exception):
    pass


PLAYBACK_CHUNK_SAMPLES = 4800  # ~200 ms at 24kHz for snappy pause/stop/skip


def _open_output_stream(sample_rate):
    try:
        s = sd.OutputStream(samplerate=sample_rate, channels=1, dtype="float32")
        s.start()
        return s
    except Exception as first:
        log(f"Audio device open failed ({first}); refreshing audio devices...")
        _refresh_audio_devices()
        s = sd.OutputStream(samplerate=sample_rate, channels=1, dtype="float32")
        s.start()
        return s


def _stop_current_speech(wait=True):
    """Cancel any in-flight or paused speech and optionally wait for its stream to close."""
    global is_speaking, is_paused, _speech_gen
    with _speech_gen_lock:
        _speech_gen += 1
        t = _active_speech_thread
    is_speaking = False
    is_paused = False
    if wait and t is not None and t.is_alive() and t is not threading.current_thread():
        t.join(timeout=1.5)


def start_speaking(text):
    """Interrupt any current/paused reading and start speaking new text."""
    global _speech_gen, _active_speech_thread
    _stop_current_speech(wait=True)
    with _speech_gen_lock:
        _speech_gen += 1
        gen = _speech_gen
    t = threading.Thread(target=speak_text, args=(text, gen), daemon=True)
    _active_speech_thread = t
    t.start()


def speak_text(text, gen=None):
    """Synthesize and play text sentence-by-sentence with Prev/Next support."""
    global is_processing, is_speaking, is_paused, _skip_delta, _last_spoken_text

    if gen is None:
        with _speech_gen_lock:
            gen = _speech_gen

    _last_spoken_text = text
    is_processing = True
    is_speaking = True
    is_paused = False
    sync_external_config()
    with _skip_lock:
        _skip_delta = 0
    was_stopped = False

    spoken_text = normalize_for_speech(text)
    sentences = split_sentences(spoken_text)
    total = len(sentences)
    use_server = server_is_alive()
    mode_str = f"server ({TTS_SERVER_URL})" if use_server else "local"

    # Cache synthesized audio per (index, voice, speed) so Prev/Replay is instant
    cache = {}
    stream = None
    stream_sr = None

    try:
        _ui_bridge.tray_state_changed.emit("speaking")
        if not _paused_app_ids:
            pause_other_media()
        play_start_sound()
        log(f'Speaking ({total} sentence{"s" if total != 1 else ""}, via {mode_str}): '
            f'"{text[:80]}{"..." if len(text) > 80 else ""}"')

        _ui_bridge.show_hud.emit(sentences[0], current_speed)

        idx = 0
        while 0 <= idx < total:
            if not is_speaking or gen != _speech_gen:
                raise StopSpeaking()

            sent = sentences[idx]
            key = (idx, current_voice, round(current_speed, 2))
            if key in cache:
                audio, sr = cache[key]
            else:
                audio, sr = synthesize_sentence(sent, current_voice, current_speed, use_server)
                cache[key] = (audio, sr)

            if not is_speaking or gen != _speech_gen:
                raise StopSpeaking()

            # Pre-synthesize next sentence in background while current plays
            if idx + 1 < total:
                next_idx = idx + 1
                next_key = (next_idx, current_voice, round(current_speed, 2))
                if next_key not in cache:
                    def _prefetch(ni=next_idx, nk=next_key, s_txt=sentences[next_idx],
                                  v=current_voice, sp=current_speed, us=use_server, g=gen):
                        try:
                            if is_speaking and g == _speech_gen:
                                cache[nk] = synthesize_sentence(s_txt, v, sp, us)
                        except Exception:
                            pass
                    threading.Thread(target=_prefetch, daemon=True).start()

            if stream is None or stream_sr != sr:
                if stream is not None:
                    stream.stop()
                    stream.close()
                stream = _open_output_stream(sr)
                stream_sr = sr

            duration = len(audio) / float(sr) if sr > 0 else 0.0
            _ui_bridge.update_sentence.emit(sent, duration, idx, total)

            offset = 0
            jumped = False
            while offset < len(audio):
                if not is_speaking or gen != _speech_gen:
                    raise StopSpeaking()

                with _skip_lock:
                    if _skip_delta != 0:
                        delta = _skip_delta
                        _skip_delta = 0
                        idx = max(0, idx + delta)
                        jumped = True
                        break

                while is_paused and is_speaking and gen == _speech_gen:
                    with _skip_lock:
                        if _skip_delta != 0:
                            break
                    time.sleep(0.04)

                if not is_speaking or gen != _speech_gen:
                    raise StopSpeaking()

                end = offset + PLAYBACK_CHUNK_SAMPLES
                stream.write(audio[offset:end])
                offset = end

            if not jumped:
                idx += 1

        if stream is not None and is_speaking and gen == _speech_gen:
            stream.write(np.zeros(PLAYBACK_CHUNK_SAMPLES, dtype=np.float32))

    except StopSpeaking:
        was_stopped = True
        log("Speech stopped.")

    except Exception as e:
        log(f"TTS error: {e}")
        write_error_log(e)
        play_error_sound()
        if gen == _speech_gen:
            _ui_bridge.tray_state_changed.emit("error")
            time.sleep(1.5)

    else:
        if not was_stopped and gen == _speech_gen:
            play_done_sound()
            log("Finished speaking.")

    finally:
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        # Only run teardown if we weren't superseded by a newer reading request
        if gen == _speech_gen:
            is_processing = False
            is_speaking = False
            is_paused = False
            if not was_stopped and hud_prefs.get("hud_keep_open", False):
                _ui_bridge.reading_finished.emit()
            else:
                _ui_bridge.hide_hud.emit()
            resume_other_media()
            _ui_bridge.tray_state_changed.emit("ready")


# ---------------------------------------------------------------------------
# Mode 1: Read selected text
# ---------------------------------------------------------------------------
def on_read_selected():
    try:
        log("Grabbing selected text...")
        release_modifiers()

        try:
            old_clip = pyperclip.paste()
        except Exception:
            old_clip = ""

        try:
            pyperclip.copy("")
        except Exception:
            pass

        send_copy()
        time.sleep(0.22)

        try:
            text = pyperclip.paste()
        except Exception:
            text = ""

        try:
            pyperclip.copy(old_clip)
        except Exception:
            pass

        if not text or not text.strip():
            log("No text selected.")
            play_error_sound()
            return

        text = clean_text_for_speech(text)
        threading.Thread(target=start_speaking, args=(text,), daemon=True).start()
    except Exception as e:
        log(f"ERROR in on_read_selected: {e}")
        write_error_log(e)
        play_error_sound()


# ---------------------------------------------------------------------------
# Mode 2: OCR screen region
# ---------------------------------------------------------------------------
def on_ocr_region():
    if is_speaking or is_paused:
        _stop_current_speech(wait=False)
    log("Opening OCR region selector...")
    play_ocr_ready_sound()
    _ui_bridge.open_ocr.emit()


def _macos_vision_ocr(pil_image):
    """OCR via Apple's Vision framework (macOS built-in)."""
    import Quartz
    import Vision
    from Foundation import NSData

    buf = io.BytesIO()
    pil_image.convert("RGB").save(buf, format="PNG")
    png = buf.getvalue()
    data = NSData.dataWithBytes_length_(png, len(png))
    src = Quartz.CGImageSourceCreateWithData(data, None)
    if src is None:
        return ""
    cg_image = Quartz.CGImageSourceCreateImageAtIndex(src, 0, None)

    request = Vision.VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(1)
    request.setUsesLanguageCorrection_(True)

    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cg_image, None)
    handler.performRequests_error_([request], None)

    lines = []
    for observation in (request.results() or []):
        candidates = observation.topCandidates_(1)
        if candidates and len(candidates) > 0:
            lines.append(candidates[0].string())
    return "\n".join(lines).strip()


def run_ocr(pil_image):
    if IS_WINDOWS:
        from winocr import recognize_pil_sync
        return recognize_pil_sync(pil_image, lang=OCR_LANGUAGE)["text"].strip()
    if IS_MAC:
        return _macos_vision_ocr(pil_image)
    import pytesseract
    return pytesseract.image_to_string(pil_image).strip()


def capture_and_ocr(x, y, w, h):
    def _worker():
        global is_processing
        is_processing = True
        _ui_bridge.tray_state_changed.emit("processing")
        try:
            time.sleep(0.12)
            with mss.mss() as sct:
                raw = sct.grab({"left": x, "top": y, "width": w, "height": h})
                img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

            log("Running OCR on captured region...")
            text = run_ocr(img).strip()
            if not text:
                log("OCR found no text.")
                play_error_sound()
                is_processing = False
                _ui_bridge.tray_state_changed.emit("ready")
                return

            text = clean_text_for_speech(text)
            log(f'OCR result: "{text[:80]}{"..." if len(text) > 80 else ""}"')
            start_speaking(text)
        except Exception as e:
            log(f"OCR error: {e}")
            write_error_log(e)
            play_error_sound()
            is_processing = False
            _ui_bridge.tray_state_changed.emit("ready")

    threading.Thread(target=_worker, daemon=True).start()


# ---------------------------------------------------------------------------
# Playback & Speed Controls
# ---------------------------------------------------------------------------
def on_stop():
    global is_speaking, is_paused
    if is_speaking:
        is_speaking = False
        is_paused = False
        _ui_bridge.hide_hud.emit()
        play_stop_sound()
    else:
        # Also dismiss the pill if it stayed open via "Keep Open"
        _ui_bridge.hide_hud.emit()


def toggle_pause():
    global is_paused
    if is_speaking:
        is_paused = not is_paused
        log("Paused" if is_paused else "Resumed")
        _ui_bridge.update_paused.emit(is_paused)
    elif not is_processing and _last_spoken_text:
        # If pill stayed open after finishing, Play / Spacebar replays it
        threading.Thread(target=start_speaking, args=(_last_spoken_text,), daemon=True).start()


def skip_sentence(delta):
    global _skip_delta
    if is_speaking:
        with _skip_lock:
            _skip_delta += delta


def adjust_speed(delta):
    global current_speed
    new_speed = round(max(SPEED_MIN, min(SPEED_MAX, current_speed + delta)), 2)
    if new_speed != current_speed:
        current_speed = new_speed
        log(f"Speed: {current_speed}x")
        save_preferences()
        _ui_bridge.update_speed.emit(current_speed)
        _beep_sequence([(950 + int(current_speed * 200), 40)])


def change_voice(voice_id):
    global current_voice
    if voice_id == current_voice:
        return
    current_voice = voice_id
    log(f"Voice changed to: {voice_id}")
    save_preferences()


def update_hud_prefs(new_prefs):
    hud_prefs.update(new_prefs)
    save_preferences()


# ---------------------------------------------------------------------------
# Qt Main-Thread Bridge & System Tray Icon
# ---------------------------------------------------------------------------
class UIBridge(QObject):
    show_hud = Signal(str, float)
    update_sentence = Signal(str, float, int, int)
    update_paused = Signal(bool)
    update_speed = Signal(float)
    reading_finished = Signal()
    hide_hud = Signal()
    open_ocr = Signal()
    tray_state_changed = Signal(str)
    quit_requested = Signal()


def make_tray_qicon(bg_hex: str) -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(bg_hex))
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)

    # Crisp white speaker glyph
    p.setBrush(QColor("#ffffff"))
    poly = QPolygon([
        QPoint(18, 25), QPoint(27, 25), QPoint(37, 16),
        QPoint(37, 48), QPoint(27, 39), QPoint(18, 39),
    ])
    p.drawPolygon(poly)
    p.end()
    return QIcon(pm)


def build_tray(app: QApplication, bridge: UIBridge):
    icons = {
        "ready": make_tray_qicon("#0d9488"),       # Teal
        "speaking": make_tray_qicon("#38bdf8"),    # Sky blue
        "processing": make_tray_qicon("#f59e0b"),  # Amber
        "error": make_tray_qicon("#64748b"),       # Slate
    }
    tooltips = {
        "ready": "TTS Reader — Ready",
        "speaking": "TTS Reader — Speaking...",
        "processing": "TTS Reader — Processing OCR...",
        "error": "TTS Reader — Error",
    }

    tray = QSystemTrayIcon(icons["ready"], app)
    tray.setToolTip(tooltips["ready"])

    menu = QMenu()
    header = QAction("TTS Reader", menu)
    header.setEnabled(False)
    menu.addAction(header)
    menu.addSeparator()

    voice_menu = menu.addMenu("Voice")
    voice_group = QActionGroup(voice_menu)
    voice_group.setExclusive(True)

    for group_name, voices in get_voice_catalog().items():
        sub = voice_menu.addMenu(group_name)
        for display_name, vid in voices:
            act = QAction(display_name, sub, checkable=True)
            act.setChecked(vid == current_voice)
            act.triggered.connect(lambda checked, v=vid: change_voice(v))
            voice_group.addAction(act)
            sub.addAction(act)

    menu.addSeparator()
    quit_act = QAction("Quit TTS Reader", menu)
    quit_act.triggered.connect(bridge.quit_requested.emit)
    menu.addAction(quit_act)

    tray.setContextMenu(menu)
    tray.show()

    def _on_state(state):
        tray.setIcon(icons.get(state, icons["ready"]))
        tray.setToolTip(tooltips.get(state, "TTS Reader"))

    bridge.tray_state_changed.connect(_on_state)
    return tray, menu  # keep references alive


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main():
    global _ui_bridge

    print("=" * 52)
    print("  Text-to-Speech Reader (Modern PySide6 HUD)")
    print("=" * 52)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    bridge = UIBridge()
    _ui_bridge = bridge

    hud = ReadingHUD(
        initial_speed=current_speed,
        voice_catalog=get_voice_catalog,
        current_voice=current_voice,
        hud_prefs=hud_prefs,
    )
    hud.pause_clicked.connect(toggle_pause)
    hud.stop_clicked.connect(on_stop)
    hud.prev_clicked.connect(lambda: skip_sentence(-1))
    hud.next_clicked.connect(lambda: skip_sentence(1))
    hud.speed_delta_requested.connect(adjust_speed)
    hud.voice_selected.connect(change_voice)
    hud.hud_prefs_changed.connect(update_hud_prefs)

    ocr_overlay = RegionSelectorOverlay()
    ocr_overlay.region_selected.connect(capture_and_ocr)
    ocr_overlay.cancelled.connect(lambda: log("OCR capture cancelled."))

    bridge.show_hud.connect(hud.show_near_cursor)
    bridge.update_sentence.connect(hud.set_sentence)
    bridge.update_paused.connect(hud.set_paused)
    bridge.update_speed.connect(hud.set_speed)
    bridge.reading_finished.connect(hud.set_finished)
    bridge.hide_hud.connect(hud.fade_and_hide)
    bridge.open_ocr.connect(ocr_overlay.begin_capture)

    managed = "--managed" in sys.argv
    if managed:
        tray, _tray_menu = None, None
        log("Managed by AI Tray — own tray icon hidden.")
    else:
        tray, _tray_menu = build_tray(app, bridge)

    def _shutdown():
        log("Shutting down TTS Reader...")
        unregister_hotkeys()
        resume_other_media()
        if tray is not None:
            tray.hide()
        app.quit()

    bridge.quit_requested.connect(_shutdown)

    # Sync external voice changes from AI Tray every 1s
    sync_timer = QTimer()
    sync_timer.start(1000)
    sync_timer.timeout.connect(lambda: sync_external_config(hud))

    # Check server connectivity on startup (non-blocking info log)
    if server_is_alive():
        log(f"Connected to AI Stack TTS server at {TTS_SERVER_URL} (0 extra VRAM).")
    else:
        log(f"TTS server not detected at {TTS_SERVER_URL} — will use local fallback on demand.")

    log(f"Voice: {current_voice}, Speed: {current_speed}x")
    print(f"  {_pretty_combo(HOTKEY_READ):<16} read selected text aloud")
    print(f"  {_pretty_combo(HOTKEY_OCR):<16} OCR a screen region")
    print(f"  {_pretty_combo(HOTKEY_PAUSE):<16} pause / resume")
    print(f"  {_pretty_combo(HOTKEY_SPEED_UP):<16} speed up")
    print(f"  {_pretty_combo(HOTKEY_SPEED_DOWN):<16} slow down")
    print(f"  {_pretty_combo(HOTKEY_QUIT):<16} quit")
    print(f"  {'Esc':<16} stop speaking\n", flush=True)

    register_hotkeys(
        [
            (HOTKEY_READ, on_read_selected),
            (HOTKEY_OCR, on_ocr_region),
            (HOTKEY_PAUSE, toggle_pause),
            (HOTKEY_SPEED_UP, lambda: adjust_speed(SPEED_STEP)),
            (HOTKEY_SPEED_DOWN, lambda: adjust_speed(-SPEED_STEP)),
            (HOTKEY_QUIT, bridge.quit_requested.emit),
        ],
        on_stop,
    )

    # Keep Ctrl+C responsive in console mode
    sig_timer = QTimer()
    sig_timer.start(250)
    sig_timer.timeout.connect(lambda: None)

    try:
        sys.exit(app.exec())
    except KeyboardInterrupt:
        _shutdown()


if __name__ == "__main__":
    main()
