"""
app.py — Pulse main server
Run:  python app.py
Open: http://localhost:5000
"""
import os, json, uuid, threading
from datetime import datetime
from pathlib import Path
from flask import Flask, render_template, request, jsonify, send_from_directory
from dotenv import load_dotenv
import atexit

load_dotenv()

# Optional Cloudinary
CLOUD_ON = False
try:
    import cloudinary, cloudinary.uploader, cloudinary.api
    if os.getenv("CLOUDINARY_CLOUD_NAME"):
        cloudinary.config(
            cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME"),
            api_key    = os.getenv("CLOUDINARY_API_KEY"),
            api_secret = os.getenv("CLOUDINARY_API_SECRET"),
            secure     = True
        )
        CLOUD_ON = True
except ImportError:
    pass

from database  import get_db
from scheduler import add_post, remove_post, run_queue, restore, upcoming

app = Flask(__name__)
app.config["SECRET_KEY"]         = os.getenv("SECRET_KEY", "pulse-local-2024")
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024

UPLOADS = Path(__file__).parent / "uploads"
UPLOADS.mkdir(exist_ok=True)

ALLOWED = {"mp4","mov","avi","mkv","webm","jpg","jpeg","png","gif","webp","mp3","wav","m4a"}

def ext_ok(fn):
    return "." in fn and fn.rsplit(".",1)[1].lower() in ALLOWED

def mtype(fn):
    e = fn.rsplit(".",1)[1].lower()
    return "video" if e in {"mp4","mov","avi","mkv","webm"} else \
           "audio" if e in {"mp3","wav","m4a"} else "image"

# ── Pages ──────────────────────────────────────────────────────────────────────
@app.route("/")
def index():    return render_template("index.html")

@app.route("/studio")
def studio():   return render_template("ai_studio.html")

@app.route("/uploads/<path:fn>")
def serve(fn):  return send_from_directory(UPLOADS, fn)

# ── Media ──────────────────────────────────────────────────────────────────────
@app.route("/api/media")
def api_media():
    db   = get_db()
    rows = db.execute("SELECT * FROM media ORDER BY uploaded_at DESC").fetchall()
    db.close()
    return jsonify([dict(r) for r in rows])

@app.route("/api/media/upload", methods=["POST"])
def api_upload():
    if "file" not in request.files:
        return jsonify({"error": "No file"}), 400
    f = request.files["file"]
    if not f.filename or not ext_ok(f.filename):
        return jsonify({"error": "File type not allowed"}), 400

    mid  = uuid.uuid4().hex
    ext  = f.filename.rsplit(".",1)[1].lower()
    fn   = f"{mid}.{ext}"
    dest = UPLOADS / fn
    f.save(str(dest))
    size = dest.stat().st_size
    mt   = mtype(f.filename)

    cloud_url = cloud_id = None
    if CLOUD_ON and mt in ("video","image"):
        try:
            res = cloudinary.uploader.upload(
                str(dest),
                resource_type = "video" if mt == "video" else "image",
                public_id     = f"pulse/{mid}", overwrite=True)
            cloud_url = res["secure_url"]
            cloud_id  = res["public_id"]
        except Exception as e:
            app.logger.warning(f"Cloudinary skip: {e}")

    db = get_db()
    db.execute(
        "INSERT INTO media VALUES (?,?,?,?,?,?,?,?)",
        (mid, fn, f.filename, mt, size, cloud_url, cloud_id,
         datetime.utcnow().isoformat()))
    db.commit(); db.close()
    return jsonify({"id": mid, "filename": fn, "original_name": f.filename,
                    "media_type": mt, "size": size, "cloudinary_url": cloud_url})

@app.route("/api/media/<mid>", methods=["DELETE"])
def api_del_media(mid):
    db  = get_db()
    row = db.execute("SELECT * FROM media WHERE id=?", (mid,)).fetchone()
    if row:
        p = UPLOADS / row["filename"]
        if p.exists(): p.unlink()
        if row["cloudinary_id"] and CLOUD_ON:
            try:
                rtype = "video" if row["media_type"] == "video" else "image"
                cloudinary.uploader.destroy(row["cloudinary_id"], resource_type=rtype)
            except Exception: pass
        db.execute("DELETE FROM media WHERE id=?", (mid,))
        db.commit()
    db.close()
    return jsonify({"ok": True})

# ── Posts ──────────────────────────────────────────────────────────────────────
@app.route("/api/posts")
def api_posts():
    db   = get_db()
    rows = db.execute("""
        SELECT p.*, m.original_name, m.media_type, m.filename, m.cloudinary_url
        FROM posts p JOIN media m ON p.media_id=m.id
        ORDER BY p.created_at DESC
    """).fetchall()
    db.close()
    return jsonify([dict(r) for r in rows])

@app.route("/api/posts", methods=["POST"])
def api_create_post():
    d   = request.json
    pid = uuid.uuid4().hex
    now = datetime.utcnow().isoformat()
    db  = get_db()
    db.execute(
        "INSERT INTO posts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (pid, d["media_id"], d.get("title",""), d["caption"],
         d.get("hashtags",""), json.dumps(d["platforms"]),
         d["schedule_type"], d.get("scheduled_at"), d.get("cron_expr"),
         "pending", now, None, None))
    db.commit(); db.close()
    add_post(pid, d["schedule_type"], d.get("scheduled_at"), d.get("cron_expr"))
    return jsonify({"id": pid})

@app.route("/api/posts/<pid>", methods=["DELETE"])
def api_del_post(pid):
    remove_post(pid)
    db = get_db()
    db.execute("DELETE FROM posts WHERE id=?", (pid,))
    db.commit(); db.close()
    return jsonify({"ok": True})

@app.route("/api/posts/<pid>/publish", methods=["POST"])
def api_pub_now(pid):
    from publishers import run_post
    threading.Thread(target=run_post, args=[pid], daemon=True).start()
    return jsonify({"ok": True})

@app.route("/api/posts/queue/run", methods=["POST"])
def api_run_queue():
    n = run_queue()
    return jsonify({"ok": True, "started": n})

# ── Accounts ───────────────────────────────────────────────────────────────────
@app.route("/api/accounts")
def api_accounts():
    db   = get_db()
    rows = db.execute("SELECT id,platform,display_name,linked_at FROM accounts").fetchall()
    db.close()
    return jsonify([dict(r) for r in rows])

@app.route("/api/accounts", methods=["POST"])
def api_save_account():
    d   = request.json
    db  = get_db()
    ex  = db.execute("SELECT id FROM accounts WHERE platform=?", (d["platform"],)).fetchone()
    now = datetime.utcnow().isoformat()
    extra = json.dumps(d.get("extra", {}))
    if ex:
        db.execute(
            "UPDATE accounts SET display_name=?,token=?,extra=?,linked_at=? WHERE platform=?",
            (d.get("display_name",""), d.get("token",""), extra, now, d["platform"]))
        aid = ex["id"]
    else:
        aid = uuid.uuid4().hex
        db.execute("INSERT INTO accounts VALUES (?,?,?,?,?,?)",
                   (aid, d["platform"], d.get("display_name",""),
                    d.get("token",""), extra, now))
    db.commit(); db.close()
    return jsonify({"id": aid})

@app.route("/api/accounts/<platform>", methods=["DELETE"])
def api_del_account(platform):
    db = get_db()
    db.execute("DELETE FROM accounts WHERE platform=?", (platform,))
    db.commit(); db.close()
    return jsonify({"ok": True})

# ── Stats ──────────────────────────────────────────────────────────────────────
@app.route("/api/stats")
def api_stats():
    db = get_db()
    def cnt(q, *a): return db.execute(q, a).fetchone()[0]
    s = {
        "media":     cnt("SELECT COUNT(*) FROM media"),
        "posts":     cnt("SELECT COUNT(*) FROM posts"),
        "pending":   cnt("SELECT COUNT(*) FROM posts WHERE status='pending'"),
        "published": cnt("SELECT COUNT(*) FROM posts WHERE status='published'"),
        "failed":    cnt("SELECT COUNT(*) FROM posts WHERE status='failed'"),
        "accounts":  cnt("SELECT COUNT(*) FROM accounts"),
        "upcoming":  upcoming()
    }
    db.close()
    return jsonify(s)

# ── AI: System Status ──────────────────────────────────────────────────────────
@app.route("/api/ai/status")
def api_ai_status():
    from ai_engine import system_status
    return jsonify(system_status())

# ── AI: Script ─────────────────────────────────────────────────────────────────
@app.route("/api/ai/script", methods=["POST"])
def api_script():
    from ai_engine import generate_script
    d = request.json
    return jsonify(generate_script(
        d.get("description",""), d.get("style","professional"), d.get("language","English")))

# ── AI: Voices ─────────────────────────────────────────────────────────────────
@app.route("/api/ai/voices")
def api_voices():
    from ai_engine import list_voices
    return jsonify({"ok": True, "voices": list_voices()})

# ── AI: TTS ────────────────────────────────────────────────────────────────────
@app.route("/api/ai/tts", methods=["POST"])
def api_tts():
    from ai_engine import text_to_speech
    d = request.json
    return jsonify(text_to_speech(
        d["script"],
        d.get("voice_id", "en"),
        int(d.get("rate", 150)),
        int(d.get("pitch", 50)),
        float(d.get("volume", 1.0))))

# ── AI: Merge ──────────────────────────────────────────────────────────────────
@app.route("/api/ai/merge", methods=["POST"])
def api_merge():
    from ai_engine import merge, download_url
    d          = request.json
    video_src  = d.get("video_url","")
    audio_path = d.get("audio_path","")
    mode       = d.get("mode","duck")

    # Resolve video to local path
    local_vid = None
    if video_src.startswith("http"):
        ext       = video_src.split("?")[0].split(".")[-1] or "mp4"
        local_vid = download_url(video_src, ext)
        video_path = local_vid
    else:
        video_path = str(UPLOADS / video_src) if not video_src.startswith("/") else video_src

    # Resolve audio to absolute path
    if audio_path and not audio_path.startswith("/"):
        audio_path = str(UPLOADS / audio_path)

    result = merge(video_path, audio_path, mode)

    if local_vid:
        try: Path(local_vid).unlink()
        except: pass

    if result["ok"] and CLOUD_ON:
        try:
            up = cloudinary.uploader.upload(
                result["output_path"], resource_type="video",
                public_id=f"pulse/merged/{uuid.uuid4().hex[:8]}")
            result["cloudinary_url"] = up["secure_url"]
            mid = uuid.uuid4().hex
            db  = get_db()
            db.execute("INSERT INTO media VALUES (?,?,?,?,?,?,?,?)",
                       (mid, result["filename"], "ai_"+result["filename"],
                        "video", 0, result["cloudinary_url"], up["public_id"],
                        datetime.utcnow().isoformat()))
            db.commit(); db.close()
            result["media_id"] = mid
        except Exception as e:
            app.logger.warning(f"Cloudinary merge: {e}")

    return jsonify(result)

# ── AI: Voice clones ───────────────────────────────────────────────────────────
@app.route("/api/ai/clones")
def api_list_clones():
    from ai_engine import list_voice_clones
    return jsonify({"ok": True, "clones": list_voice_clones()})

@app.route("/api/ai/clones", methods=["POST"])
def api_create_clone():
    from ai_engine import create_voice_clone
    if "file" not in request.files:
        return jsonify({"ok": False, "error": "Audio file required"}), 400
    f    = request.files["file"]
    name = request.form.get("name","My Voice")
    desc = request.form.get("description","")
    tmp  = UPLOADS / f"sample_{uuid.uuid4().hex[:8]}{Path(f.filename).suffix}"
    f.save(str(tmp))
    r    = create_voice_clone(name, str(tmp), desc)
    tmp.unlink(missing_ok=True)
    return jsonify(r)

@app.route("/api/ai/clones/<clone_id>", methods=["DELETE"])
def api_del_clone(clone_id):
    from ai_engine import delete_voice_clone
    return jsonify(delete_voice_clone(clone_id))

@app.route("/api/ai/clones/<clone_id>/tts", methods=["POST"])
def api_clone_tts(clone_id):
    from ai_engine import clone_tts
    d = request.json
    return jsonify(clone_tts(d["script"], clone_id))

# ── AI: B-Roll ─────────────────────────────────────────────────────────────────
@app.route("/api/ai/broll")
def api_broll():
    from ai_engine import search_broll
    q      = request.args.get("q","")
    n      = int(request.args.get("n",9))
    orient = request.args.get("orient","landscape")
    if not q: return jsonify({"ok": False, "error": "q required"}), 400
    return jsonify(search_broll(q, n, orient))

@app.route("/api/ai/broll/keywords", methods=["POST"])
def api_broll_kw():
    from ai_engine import broll_keywords
    script = request.json.get("script","")
    return jsonify({"ok": True, "keywords": broll_keywords(script)})

# ── Register media record ──────────────────────────────────────────────────────
@app.route("/api/media/register", methods=["POST"])
def api_register():
    d   = request.json
    mid = uuid.uuid4().hex
    fn  = d.get("filename","ai.mp4")
    db  = get_db()
    db.execute("INSERT INTO media VALUES (?,?,?,?,?,?,?,?)",
               (mid, fn, d.get("original_name","ai_processed.mp4"),
                d.get("media_type","video"), 0,
                d.get("cloudinary_url"), d.get("cloudinary_id"),
                datetime.utcnow().isoformat()))
    db.commit(); db.close()
    return jsonify({"ok": True, "id": mid})

# ── Ollama models list ─────────────────────────────────────────────────────────
@app.route("/api/ai/ollama/models")
def api_ollama_models():
    from ai_engine import ollama_running, ollama_models
    return jsonify({"running": ollama_running(), "models": ollama_models()})

# ── Run ────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    restore()
    app.run(debug=True, host="0.0.0.0", port=5000, use_reloader=False)
