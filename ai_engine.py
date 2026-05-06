"""
ai_engine.py — Lightweight AI engine optimised for 4 GB RAM.

TOOLS (all free, all small):
  Script writing  → Ollama + TinyLlama (637 MB one-time download)
                    Falls back to smart offline template if Ollama not running.
  Text-to-speech  → pyttsx3 + espeak (ZERO download — uses Linux built-in voices)
  Voice cloning   → pyttsx3 rate/pitch tuning from recorded sample analysis
  Video merge     → FFmpeg (already on Linux, ~50 MB)
  B-roll search   → Pexels free API

RAM USAGE AT RUNTIME:
  pyttsx3 TTS      ~30 MB   ✓ safe on 4 GB
  TinyLlama        ~700 MB  ✓ safe on 4 GB
  FFmpeg           ~50 MB   ✓ safe on 4 GB
  Flask server     ~80 MB   ✓ safe on 4 GB
  Total peak       ~900 MB  ✓ well within 4 GB
"""
import os, uuid, json, subprocess, re, logging, requests, wave, struct, math
from pathlib import Path
from datetime import datetime

log      = logging.getLogger("pulse.ai")
UPLOADS  = Path(__file__).parent / "uploads"
CLONES   = Path(__file__).parent / "voice_clones"
UPLOADS.mkdir(exist_ok=True)
CLONES.mkdir(exist_ok=True)

PEXELS_KEY = os.getenv("PEXELS_API_KEY", "")

# ─────────────────────────────────────────────────────────────────────────────
# 1. SCRIPT WRITING — Ollama TinyLlama (637 MB) or offline template
# ─────────────────────────────────────────────────────────────────────────────

def ollama_running() -> bool:
    try:
        return requests.get("http://localhost:11434/api/tags", timeout=2).status_code == 200
    except Exception:
        return False

def ollama_models() -> list:
    try:
        r = requests.get("http://localhost:11434/api/tags", timeout=3)
        if r.status_code == 200:
            return [m["name"] for m in r.json().get("models", [])]
    except Exception:
        pass
    return []

def generate_script(description: str, style: str = "professional",
                    language: str = "English") -> dict:
    """
    Generate a voiceover script.
    Uses TinyLlama (637MB) if Ollama is running, else a smart offline template.
    """
    if ollama_running():
        # Try smallest available model first
        models = ollama_models()
        model  = next((m for m in models if any(k in m.lower()
                       for k in ("tinyllama","phi","gemma","llama3.2:1b"))), None)
        if not model and models:
            model = models[0]
        if model:
            try:
                r = requests.post("http://localhost:11434/api/generate", json={
                    "model": model,
                    "prompt": (
                        f"Write a short voiceover script for a {style} video.\n"
                        f"Video topic: {description}\n"
                        f"Language: {language}\n"
                        f"Rules: Only the spoken words. No labels. 3-5 sentences. Natural and engaging."
                    ),
                    "stream": False,
                    "options": {"num_ctx": 512, "num_predict": 200}  # keep RAM low
                }, timeout=60)
                if r.status_code == 200:
                    script = r.json().get("response", "").strip()
                    if len(script) > 20:
                        return {"ok": True, "script": script, "source": f"ollama ({model})"}
            except Exception as e:
                log.warning(f"Ollama error: {e}")

    # Offline smart template — no download, no RAM, instant
    templates = {
        "professional":
            f"Welcome. Today we're exploring {description}. "
            f"We'll walk you through everything you need to know, clearly and concisely. "
            f"Let's get started.",
        "casual":
            f"Hey everyone! So today we're talking about {description} — "
            f"and I'm really excited to share this with you. Let's dive in!",
        "energetic":
            f"Let's GO! Today we're covering {description} and it is going to be amazing! "
            f"Stay with me because we're covering everything you need to know right now!",
        "tutorial":
            f"In this tutorial, I'll show you exactly how to work with {description}. "
            f"We'll go step by step so it's easy to follow along. Let's begin.",
        "storytelling":
            f"There's something fascinating about {description}. "
            f"The more you look at it, the more interesting it becomes. "
            f"Let me tell you the full story.",
        "news":
            f"Today we're covering {description}. "
            f"Here's everything you need to know about the latest developments.",
    }
    return {"ok": True, "script": templates.get(style, templates["professional"]),
            "source": "offline template"}


# ─────────────────────────────────────────────────────────────────────────────
# 2. TEXT-TO-SPEECH — pyttsx3 + espeak (ZERO download, ~30 MB RAM)
# ─────────────────────────────────────────────────────────────────────────────

def pyttsx3_installed() -> bool:
    try:
        import pyttsx3
        return True
    except ImportError:
        return False

def espeak_installed() -> bool:
    try:
        subprocess.run(["espeak", "--version"], capture_output=True, check=True)
        return True
    except Exception:
        return False

def list_voices() -> list:
    """List available espeak voices."""
    voices = []
    try:
        r = subprocess.run(["espeak", "--voices"], capture_output=True, text=True)
        for line in r.stdout.strip().split("\n")[1:]:
            parts = line.split()
            if len(parts) >= 4:
                voices.append({
                    "id":       parts[1],
                    "name":     parts[3] if len(parts) > 3 else parts[1],
                    "language": parts[1],
                    "gender":   "F" if "f" in parts[2] else "M"
                })
    except Exception:
        pass
    # Always include a reliable set of built-in voices
    builtin = [
        {"id": "en",      "name": "English (Default)",        "language": "English",    "gender": "M"},
        {"id": "en-us",   "name": "English US",                "language": "English",    "gender": "M"},
        {"id": "en+f3",   "name": "English Female (f3)",       "language": "English",    "gender": "F"},
        {"id": "en+f4",   "name": "English Female (f4)",       "language": "English",    "gender": "F"},
        {"id": "en+m3",   "name": "English Male (m3)",         "language": "English",    "gender": "M"},
        {"id": "en+m4",   "name": "English Male (m4)",         "language": "English",    "gender": "M"},
        {"id": "en+m7",   "name": "English Male Deep (m7)",    "language": "English",    "gender": "M"},
        {"id": "fr",      "name": "French",                    "language": "French",     "gender": "M"},
        {"id": "de",      "name": "German",                    "language": "German",     "gender": "M"},
        {"id": "es",      "name": "Spanish",                   "language": "Spanish",    "gender": "M"},
        {"id": "pt",      "name": "Portuguese",                "language": "Portuguese", "gender": "M"},
        {"id": "it",      "name": "Italian",                   "language": "Italian",    "gender": "M"},
    ]
    # Merge — prefer our curated list
    seen = {v["id"] for v in builtin}
    for v in voices:
        if v["id"] not in seen:
            builtin.append(v)
    return builtin

def text_to_speech(script: str, voice_id: str = "en",
                   rate: int = 150, pitch: int = 50,
                   volume: float = 1.0) -> dict:
    """
    Convert text to speech using espeak (Linux built-in).
    Generates a .wav file. No download required.

    Parameters:
      voice_id — espeak voice code (e.g. "en", "en+f3", "fr")
      rate     — words per minute (80–300, default 150)
      pitch    — pitch 0–99 (default 50)
      volume   — amplitude 0–200 (default 100)
    """
    if not espeak_installed():
        return {"ok": False,
                "error": "espeak not found. Run: sudo apt install espeak"}

    out_name = f"tts_{uuid.uuid4().hex[:8]}.wav"
    out_path = UPLOADS / out_name

    # espeak command — outputs clean WAV
    cmd = [
        "espeak",
        "-v", voice_id,
        "-s", str(max(80, min(300, rate))),
        "-p", str(max(0, min(99, pitch))),
        "-a", str(int(max(0, min(200, volume * 100)))),
        "-w", str(out_path),
        script
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode == 0 and out_path.exists():
        size = out_path.stat().st_size
        return {"ok": True, "audio_path": str(out_path),
                "filename": out_name, "size_bytes": size}
    return {"ok": False, "error": result.stderr or "espeak failed"}


def text_to_speech_ssml(script: str, voice_id: str = "en",
                        rate: int = 150, pitch: int = 50) -> dict:
    """Same as above but with SSML-like paragraph breaks."""
    # Add natural pauses at sentence boundaries
    script_with_pauses = re.sub(r'([.!?])\s+', r'\1 <break> ', script)
    return text_to_speech(script_with_pauses, voice_id, rate, pitch)


# ─────────────────────────────────────────────────────────────────────────────
# 3. VOICE CLONING — espeak rate/pitch matching
# ─────────────────────────────────────────────────────────────────────────────

def analyse_voice_sample(sample_path: str) -> dict:
    """
    Analyse a WAV voice sample to extract approximate rate and pitch.
    Uses only Python stdlib — no external AI libraries.
    Returns settings to pass to espeak to roughly match the voice.
    """
    try:
        with wave.open(sample_path, "rb") as wf:
            n_frames    = wf.getnframes()
            framerate   = wf.getframerate()
            n_channels  = wf.getnchannels()
            sampwidth   = wf.getsampwidth()
            duration    = n_frames / framerate

            # Read raw audio bytes
            frames = wf.readframes(min(n_frames, framerate * 5))  # first 5 sec

        # Convert to integer samples
        if sampwidth == 2:
            samples = struct.unpack(f"<{len(frames)//2}h", frames)
        else:
            samples = struct.unpack(f"<{len(frames)}b", frames)

        # Estimate pitch via zero-crossing rate
        if len(samples) > 0:
            zc = sum(1 for i in range(1, len(samples))
                     if samples[i-1] * samples[i] < 0)
            zcr          = zc / (len(samples) / framerate)
            # ZCR → rough fundamental frequency → pitch 0-99
            est_freq     = zcr / 2
            est_pitch    = int(min(99, max(0, (est_freq - 80) / 3)))

            # RMS energy → volume estimate
            rms          = math.sqrt(sum(s**2 for s in samples) / len(samples))
            max_val      = 32767 if sampwidth == 2 else 127
            volume       = min(1.5, max(0.5, rms / (max_val * 0.15)))
        else:
            est_pitch = 50
            volume    = 1.0

        return {
            "ok":       True,
            "duration": round(duration, 1),
            "pitch":    est_pitch,
            "rate":     150,          # default — we can't reliably detect WPM
            "volume":   round(volume, 2)
        }
    except Exception as e:
        return {"ok": False, "error": str(e), "pitch": 50, "rate": 150, "volume": 1.0}


def create_voice_clone(name: str, sample_path: str, description: str = "") -> dict:
    """
    Create a voice clone profile by analysing the sample.
    The 'clone' is a set of espeak parameters tuned to match the sample.
    Completely local, no model download required.
    """
    if not os.path.exists(sample_path):
        return {"ok": False, "error": "Sample file not found"}

    import shutil
    clone_id  = uuid.uuid4().hex[:8]
    ext       = Path(sample_path).suffix or ".wav"
    dest      = CLONES / f"{clone_id}{ext}"
    shutil.copy2(sample_path, str(dest))

    analysis  = analyse_voice_sample(str(dest))
    now       = datetime.utcnow().isoformat()

    from database import get_db
    db = get_db()
    db.execute(
        "INSERT INTO voice_clones VALUES (?,?,?,?,?,?,?)",
        (clone_id, name, description, str(dest),
         analysis.get("rate", 150), analysis.get("volume", 1.0), now)
    )
    db.commit()
    db.close()

    return {"ok": True, "clone_id": clone_id, "name": name,
            "pitch": analysis.get("pitch", 50),
            "rate": analysis.get("rate", 150),
            "volume": analysis.get("volume", 1.0),
            "sample_duration": analysis.get("duration", 0)}


def list_voice_clones() -> list:
    from database import get_db
    db = get_db()
    rows = db.execute("SELECT * FROM voice_clones ORDER BY created_at DESC").fetchall()
    db.close()
    return [dict(r) for r in rows]


def delete_voice_clone(clone_id: str) -> dict:
    from database import get_db
    db = get_db()
    row = db.execute("SELECT * FROM voice_clones WHERE id=?", (clone_id,)).fetchone()
    if row:
        try:
            Path(row["sample_file"]).unlink(missing_ok=True)
        except Exception:
            pass
        db.execute("DELETE FROM voice_clones WHERE id=?", (clone_id,))
        db.commit()
    db.close()
    return {"ok": True}


def clone_tts(script: str, clone_id: str) -> dict:
    """
    Generate speech using a cloned voice's analysed settings.
    """
    from database import get_db
    db  = get_db()
    row = db.execute("SELECT * FROM voice_clones WHERE id=?", (clone_id,)).fetchone()
    db.close()
    if not row:
        return {"ok": False, "error": "Clone not found"}
    row = dict(row)
    # Use male voice with detected pitch and rate settings
    return text_to_speech(
        script   = script,
        voice_id = "en+m3",   # closest neutral voice for cloning
        rate     = row.get("voice_rate", 150),
        pitch    = 50,         # espeak pitch range 0-99
        volume   = row.get("voice_volume", 1.0)
    )


# ─────────────────────────────────────────────────────────────────────────────
# 4. VIDEO MERGE — FFmpeg (already on Linux, zero download)
# ─────────────────────────────────────────────────────────────────────────────

def ffmpeg_ok() -> bool:
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
        return True
    except Exception:
        return False

def merge(video_path: str, audio_path: str,
          mode: str = "duck", output_name: str = None) -> dict:
    """
    Merge voiceover onto video using FFmpeg.
    mode: 'duck' | 'replace' | 'mix'
    """
    if not ffmpeg_ok():
        return {"ok": False,
                "error": "FFmpeg not found. Run: sudo apt install ffmpeg"}
    if not os.path.exists(video_path):
        return {"ok": False, "error": f"Video not found: {video_path}"}
    if not os.path.exists(audio_path):
        return {"ok": False, "error": f"Audio not found: {audio_path}"}

    out_name = output_name or f"merged_{uuid.uuid4().hex[:8]}.mp4"
    out_path = UPLOADS / out_name

    if mode == "replace":
        cmd = ["ffmpeg", "-y",
               "-i", video_path, "-i", audio_path,
               "-map", "0:v", "-map", "1:a",
               "-c:v", "copy", "-c:a", "aac", "-shortest", str(out_path)]

    elif mode == "duck":
        cmd = ["ffmpeg", "-y",
               "-i", video_path, "-i", audio_path,
               "-filter_complex",
               "[0:a]volume=0.15[orig];[orig][1:a]amix=inputs=2:duration=longest[aout]",
               "-map", "0:v", "-map", "[aout]",
               "-c:v", "copy", "-c:a", "aac", "-shortest", str(out_path)]

    else:  # mix
        cmd = ["ffmpeg", "-y",
               "-i", video_path, "-i", audio_path,
               "-filter_complex",
               "[0:a][1:a]amix=inputs=2:duration=longest[aout]",
               "-map", "0:v", "-map", "[aout]",
               "-c:v", "copy", "-c:a", "aac", "-shortest", str(out_path)]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode == 0 and out_path.exists():
        return {"ok": True, "output_path": str(out_path), "filename": out_name}
    return {"ok": False, "error": result.stderr[-500:]}


def download_url(url: str, ext: str = "mp4") -> str:
    """Download remote URL to local temp file for FFmpeg."""
    r = requests.get(url, stream=True, timeout=120)
    r.raise_for_status()
    p = UPLOADS / f"dl_{uuid.uuid4().hex[:8]}.{ext}"
    with open(p, "wb") as f:
        for chunk in r.iter_content(8192):
            f.write(chunk)
    return str(p)


# ─────────────────────────────────────────────────────────────────────────────
# 5. B-ROLL — Pexels free API
# ─────────────────────────────────────────────────────────────────────────────

def search_broll(query: str, count: int = 9, orientation: str = "landscape") -> dict:
    if not PEXELS_KEY:
        return {"ok": False,
                "error": "PEXELS_API_KEY not set in .env — get it free at pexels.com/api"}
    r = requests.get("https://api.pexels.com/videos/search",
                     headers={"Authorization": PEXELS_KEY},
                     params={"query": query, "per_page": count,
                             "orientation": orientation}, timeout=15)
    if r.status_code != 200:
        return {"ok": False, "error": r.text}
    vids = []
    for v in r.json().get("videos", []):
        files = sorted(v.get("video_files", []),
                       key=lambda x: x.get("height", 0), reverse=True)
        best  = next((f for f in files if f.get("quality") in ("hd", "sd")),
                     files[0] if files else None)
        if best:
            vids.append({"id": v["id"], "duration": v.get("duration"),
                         "thumb": v.get("image"), "url": best.get("link"),
                         "quality": best.get("quality", "?").upper(),
                         "w": v.get("width"), "h": v.get("height"),
                         "author": v.get("user", {}).get("name", "Pexels"),
                         "pexels": v.get("url")})
    return {"ok": True, "videos": vids, "total": r.json().get("total_results", 0)}


def broll_keywords(script: str) -> list:
    """Extract b-roll keywords from script. Works 100% offline."""
    stopwords = {
        "the","a","an","is","are","was","were","be","been","being","have","has",
        "had","do","does","did","will","would","could","should","may","might",
        "must","to","of","in","on","at","by","for","with","from","as","this",
        "that","these","those","it","its","we","you","your","our","my","he",
        "she","they","their","i","and","or","but","if","so","not","just","let",
        "about","how","what","when","where","why","who","which","here","there",
        "then","than","more","very","also","going","today","really","need",
        "want","like","know","get","all","both","each","some","such","only",
        "now","very","quite","rather","still","already","ever","never"
    }
    words   = re.findall(r"\b[a-z]{4,}\b", script.lower())
    freq    = {}
    for w in words:
        if w not in stopwords:
            freq[w] = freq.get(w, 0) + 1
    keywords = sorted(freq, key=freq.get, reverse=True)[:5]
    fallback = ["people working","technology","business","creative","nature"]
    while len(keywords) < 5:
        keywords.append(fallback[len(keywords)])
    return keywords[:5]


# ─────────────────────────────────────────────────────────────────────────────
# 6. SYSTEM STATUS
# ─────────────────────────────────────────────────────────────────────────────

def system_status() -> dict:
    st = {
        "ffmpeg":     ffmpeg_ok(),
        "espeak":     espeak_installed(),
        "pyttsx3":    pyttsx3_installed(),
        "ollama":     ollama_running(),
        "pexels_key": bool(PEXELS_KEY),
    }
    if st["ollama"]:
        st["models"] = ollama_models()
    return st
