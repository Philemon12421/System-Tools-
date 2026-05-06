# 🎙 Pulse — Social Scheduler + AI Studio
### Built for 4 GB RAM Chromebook · Slow internet friendly · 100% Free

---

## 🧠 Why This Stack?

| Tool | RAM Used | Download | Notes |
|------|----------|----------|-------|
| **espeak** (TTS) | ~30 MB | 0 MB | Built into Linux — already on your Chromebook! |
| **FFmpeg** (merge) | ~50 MB | ~20 MB | Standard Linux tool, tiny |
| **Flask + APScheduler** | ~80 MB | ~5 MB | Lightweight Python web server |
| **SQLite** (database) | ~5 MB | 0 MB | Built into Python |
| **TinyLlama** (scripts) | ~700 MB | ~637 MB | Optional — only if you want AI-written scripts |
| **Total** | **~900 MB peak** | **~662 MB max** | ✅ Safe on 4 GB RAM |

---

## ⚙️ Installation (Chromebook Linux terminal)

### Step 1 — Install system tools
```bash
sudo apt update
sudo apt install -y python3 python3-pip python3-venv ffmpeg espeak
```
> `espeak` is the TTS engine. It's tiny (~2 MB) and generates voices instantly.

### Step 2 — Set up Python
```bash
mkdir ~/pulse
# Copy all project files into ~/pulse/
cd ~/pulse
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### Step 3 — Configure
```bash
cp .env.example .env
# Add PEXELS_API_KEY for b-roll search (free at pexels.com/api)
# Everything else is optional
```

### Step 4 — Run
```bash
source venv/bin/activate
python app.py
```
Open **http://localhost:5000** in your browser ✓

---

## ✦ Optional: AI Script Writing (637 MB download, do on Wi-Fi)

If you want AI-generated scripts (not just templates):
```bash
# Install Ollama
curl -fsSL https://ollama.ai/install.sh | sh

# Pull TinyLlama — smallest useful model (637 MB)
ollama pull tinyllama

# Start Ollama before running the app
ollama serve &
python app.py
```
After download, Ollama runs completely offline.

---

## 🎙 Voiceover Features

### espeak Built-in Voices
- **No download required** — espeak is already on your Chromebook
- Generates audio **instantly** (< 1 second per script)
- Built-in voices: English (Male/Female), French, German, Spanish, Portuguese, Italian
- Tune **speed** (80–260 wpm) and **pitch** (0–99) from the UI

### Voice Cloning (How it works)
1. Record your voice for 30+ seconds (quiet room)
2. Upload to AI Studio → Voice Clone tab
3. The app analyses pitch and speed from your WAV file (pure Python, no AI model)
4. espeak is tuned with those settings when using your "clone"
5. Result: espeak speaks with parameters tuned to sound similar to your voice

> Note: This is not deep-learning voice cloning (that requires 4+ GB RAM).
> This is acoustic parameter matching — lightweight, instant, works on 4 GB.

---

## 📅 Scheduling

### Date & Time
Pick an exact date and time — post fires automatically in the background.

### Recurring (Cron)
```
0 9 * * *         → Every day at 9:00 AM
0 18 * * 5        → Every Friday at 6:00 PM
0 12 * * 1,3,5    → Mon, Wed, Fri at noon
0 8 1 * *         → 1st of every month at 8 AM
```

### Queue
Add multiple posts → run them all with "Run Queue Now".

---

## 🔗 Platform API Tokens

### ▶ YouTube
```bash
pip install google-auth-oauthlib
python3 -c "
from google_auth_oauthlib.flow import InstalledAppFlow
flow = InstalledAppFlow.from_client_secrets_file('credentials.json',
    ['https://www.googleapis.com/auth/youtube.upload'])
creds = flow.run_local_server(port=0)
print('TOKEN:', creds.token)
"
```

### 📸 Instagram
1. https://developers.facebook.com → Create Business App
2. Add Instagram Graph API
3. Generate token with: `instagram_basic`, `instagram_content_publish`
4. Get User ID: `GET /me?fields=id&access_token=TOKEN`

### 👤 Facebook
1. Same app as Instagram
2. `GET /me/accounts?access_token=USER_TOKEN` → page_id + page_access_token

### 🎵 TikTok
1. https://developers.tiktok.com → Register
2. Request Content Posting API
3. OAuth2 → get access_token

> ⚠️ Platform tokens expire every ~60 days. Reconnect from Dashboard → Accounts.

---

## 🔧 Troubleshooting

**"espeak not found"**
```bash
sudo apt install espeak
```

**"FFmpeg not found"**
```bash
sudo apt install ffmpeg
```

**TTS audio sounds robotic**
- That's espeak — it's a basic synth, not neural TTS
- Adjust pitch/speed sliders in AI Studio for a better sound
- For better quality: consider ElevenLabs free tier (see vidsync version)

**Post fails to publish**
- Reconnect the platform in Dashboard → Accounts
- Tokens expire every ~60 days (Instagram/Facebook)

**Ollama not running (scripts use template instead)**
```bash
ollama serve &
# In another terminal:
python app.py
```

**Low memory / slow**
- Close other browser tabs
- Make sure nothing else is running
- The app uses ~900 MB at peak — should be fine on 4 GB
# System-Tools-
