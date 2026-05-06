"""
publishers.py — Posts to YouTube, Instagram, Facebook, TikTok.
All official free APIs.
"""
import json, time, uuid, requests, logging
from datetime import datetime
from database import get_db

log = logging.getLogger("pulse.publishers")


def run_post(post_id):
    db = get_db()
    try:
        post  = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        if not post: return
        post  = dict(post)
        media = db.execute("SELECT * FROM media WHERE id=?", (post["media_id"],)).fetchone()
        if not media:
            _fail(db, post_id, "Media not found"); return
        media = dict(media)

        db.execute("UPDATE posts SET status='publishing' WHERE id=?", (post_id,))
        db.commit()

        platforms = json.loads(post["platforms"])
        caption   = post["caption"] + ("\n" + post["hashtags"] if post.get("hashtags") else "")
        results   = {}

        for plat in platforms:
            acc = db.execute("SELECT * FROM accounts WHERE platform=?", (plat,)).fetchone()
            if not acc:
                _log(db, post_id, plat, "failed", "No account connected")
                results[plat] = "failed"; continue

            acc   = dict(acc)
            token = acc.get("token", "")
            extra = json.loads(acc.get("extra") or "{}")
            url   = media.get("cloudinary_url", "")

            if not url:
                _log(db, post_id, plat, "failed", "No public URL — upload to Cloudinary first")
                results[plat] = "failed"; continue

            try:
                fn = {"youtube": _yt, "instagram": _ig,
                      "facebook": _fb, "tiktok": _tt}.get(plat)
                status = fn(url, media["media_type"], caption, post, token, extra) if fn else "failed"
                _log(db, post_id, plat, status, "ok")
                results[plat] = status
            except Exception as e:
                log.error(f"[{plat}] {e}")
                _log(db, post_id, plat, "failed", str(e))
                results[plat] = "failed"

        vals  = list(results.values())
        final = ("published" if all(v == "success" for v in vals)
                 else "partial" if any(v == "success" for v in vals)
                 else "failed")
        db.execute("UPDATE posts SET status=?, published_at=? WHERE id=?",
                   (final, datetime.utcnow().isoformat(), post_id))
        db.commit()

    except Exception as e:
        log.error(f"run_post: {e}")
        _fail(db, post_id, str(e))
    finally:
        db.close()


def _fail(db, pid, msg):
    db.execute("UPDATE posts SET status='failed', error_log=? WHERE id=?", (msg, pid))
    db.commit()

def _log(db, pid, platform, status, detail):
    db.execute("INSERT INTO pub_log VALUES (?,?,?,?,?,?)",
               (uuid.uuid4().hex, pid, platform, status, detail,
                datetime.utcnow().isoformat()))
    db.commit()


def _yt(url, mtype, caption, post, token, extra):
    data = requests.get(url, timeout=120).content
    size = len(data)
    meta = {"snippet": {"title": (post.get("title") or caption)[:100],
                        "description": caption,
                        "tags": [t.lstrip("#") for t in (post.get("hashtags","")).split() if t.startswith("#")],
                        "categoryId": "22"},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}}
    init = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={"Authorization": f"Bearer {token}",
                 "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Type": "video/mp4",
                 "X-Upload-Content-Length": str(size)}, json=meta)
    if init.status_code not in (200, 201): raise Exception(f"YT init: {init.text}")
    up = requests.put(init.headers["Location"], data=data,
                      headers={"Content-Type": "video/mp4", "Authorization": f"Bearer {token}"})
    if up.status_code in (200, 201): return "success"
    raise Exception(f"YT upload: {up.text}")


def _ig(url, mtype, caption, post, token, extra):
    ig  = extra.get("ig_user_id")
    if not ig: raise Exception("ig_user_id missing")
    B   = "https://graph.instagram.com/v19.0"
    if mtype == "image":
        r = requests.post(f"{B}/{ig}/media",
                          params={"image_url": url, "caption": caption, "access_token": token})
    else:
        r = requests.post(f"{B}/{ig}/media",
                          params={"media_type": "REELS", "video_url": url,
                                  "caption": caption, "share_to_feed": "true", "access_token": token})
        if r.status_code != 200: raise Exception(f"IG container: {r.text}")
        cid = r.json()["id"]
        for _ in range(30):
            time.sleep(5)
            s = requests.get(f"{B}/{cid}", params={"fields": "status_code", "access_token": token})
            if s.json().get("status_code") == "FINISHED": break
    if r.status_code != 200: raise Exception(f"IG media: {r.text}")
    pub = requests.post(f"{B}/{ig}/media_publish",
                        params={"creation_id": r.json()["id"], "access_token": token})
    if pub.status_code == 200: return "success"
    raise Exception(f"IG pub: {pub.text}")


def _fb(url, mtype, caption, post, token, extra):
    pid = extra.get("page_id")
    pt  = extra.get("page_token", token)
    B   = "https://graph.facebook.com/v19.0"
    if mtype == "image":
        r = requests.post(f"{B}/{pid}/photos",
                          data={"url": url, "caption": caption, "access_token": pt})
    else:
        r = requests.post(f"{B}/{pid}/videos",
                          data={"file_url": url, "description": caption,
                                "title": caption[:100], "access_token": pt})
    if r.status_code == 200: return "success"
    raise Exception(f"FB: {r.text}")


def _tt(url, mtype, caption, post, token, extra):
    r = requests.post(
        "https://open.tiktokapis.com/v2/post/publish/video/init/",
        headers={"Authorization": f"Bearer {token}",
                 "Content-Type": "application/json; charset=UTF-8"},
        json={"post_info": {"title": caption[:150], "privacy_level": "PUBLIC_TO_EVERYONE",
                            "disable_duet": False, "disable_comment": False, "disable_stitch": False},
              "source_info": {"source": "PULL_FROM_URL", "video_url": url}})
    if r.status_code == 200: return "success"
    raise Exception(f"TikTok: {r.text}")
