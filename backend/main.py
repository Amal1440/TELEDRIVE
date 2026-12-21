import asyncio
import logging
import os
import shutil
import socket
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel

import db
from gdrive_service import gdrive_manager
from pixieset_template import render_pixieset_gallery
from telegram_service import tg_manager
from tunnel_service import tunnel_manager

db.ensure_dirs()
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(db.DATA_DIR / "backend.log", encoding="utf-8"),
        *([] if sys.stdout is None else [logging.StreamHandler(sys.stdout)]),
    ],
)
logger = logging.getLogger("teledrive")

import io
import urllib.parse
import zipfile

PORT = int(os.environ.get("PORT", os.environ.get("TELEDRIVE_PORT", "8765")))
PUBLIC_URL_ENV = os.environ.get("TELEDRIVE_PUBLIC_URL", "").strip().rstrip("/")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    asyncio.create_task(tg_manager.init_if_configured())
    yield
    tunnel_manager.stop()


app = FastAPI(title="TeleDrive Studio Backend", lifespan=lifespan)

app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class LoginRequest(BaseModel):
    api_id: int
    api_hash: str
    phone: str


class VerifyRequest(BaseModel):
    code: str = ""
    password: Optional[str] = None


class CreateAlbumRequest(BaseModel):
    title: str
    subtitle: str = ""
    event_date: str = ""
    photographer_name: str = "Studio Gallery"
    share_pin: str = ""
    allow_download: bool = True


class UpdateAlbumRequest(BaseModel):
    title: Optional[str] = None
    subtitle: Optional[str] = None
    event_date: Optional[str] = None
    photographer_name: Optional[str] = None
    cover_item_id: Optional[int] = None
    share_pin: Optional[str] = None
    allow_download: Optional[bool] = None
    is_public: Optional[bool] = None
    disable_right_click: Optional[bool] = None


class CreateSetRequest(BaseModel):
    name: str


class LocalUploadRequest(BaseModel):
    file_paths: List[str]
    set_id: Optional[int] = None


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


@app.get("/", response_class=HTMLResponse)
async def gallery_homepage():
    import html as _html
    albums = [a for a in db.list_albums() if a.get("is_public", 1)]
    cards = []
    for a in albums:
        slug = _html.escape(a["share_slug"])
        title = _html.escape(a["title"])
        subtitle = _html.escape(a.get("subtitle") or "")
        date = _html.escape(a.get("event_date") or "")
        cover_id = a.get("cover_item_id")
        cover_html = (
            f'<img src="/api/media/{cover_id}/thumb" alt="{title}" loading="lazy" />'
            if cover_id
            else '<div class="no-cover">No Cover</div>'
        )
        cards.append(
            f'<a class="card" href="/gallery/{slug}">'
            f'<div class="thumb">{cover_html}</div>'
            f'<div class="meta"><h2>{title}</h2>'
            f'{"<p>" + subtitle + "</p>" if subtitle else ""}'
            f'{"<span>" + date + "</span>" if date else ""}</div></a>'
        )
    grid = "".join(cards) if cards else '<p class="empty">No public galleries yet.</p>'
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>TeleDrive Studio — Galleries</title>
<style>
body{{margin:0;font-family:Georgia,serif;background:#faf9f7;color:#1d1d1b;padding:48px 24px}}
.wrap{{max-width:1100px;margin:0 auto}}
h1{{font-weight:400;letter-spacing:.08em;text-transform:uppercase;font-size:22px;margin:0 0 8px}}
.sub{{color:#6b6a65;font-family:system-ui,sans-serif;font-size:14px;margin:0 0 36px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:24px}}
.card{{text-decoration:none;color:inherit;background:#fff;border:1px solid #eceae4;overflow:hidden;transition:transform .2s}}
.card:hover{{transform:translateY(-3px)}}
.thumb{{aspect-ratio:4/3;background:#efede8;overflow:hidden;display:flex;align-items:center;justify-content:center}}
.thumb img{{width:100%;height:100%;object-fit:cover}}
.no-cover{{color:#999;font-family:system-ui,sans-serif;font-size:13px}}
.meta{{padding:16px}}.meta h2{{margin:0 0 4px;font-size:18px;font-weight:400}}
.meta p{{margin:0 0 6px;color:#6b6a65;font-family:system-ui,sans-serif;font-size:13px}}
.meta span{{color:#9a9890;font-family:system-ui,sans-serif;font-size:12px}}
.empty{{color:#6b6a65;font-family:system-ui,sans-serif}}
</style></head><body><div class="wrap">
<h1>TeleDrive Studio</h1><p class="sub">Client Galleries</p>
<div class="grid">{grid}</div></div></body></html>"""
    return HTMLResponse(page)


@app.get("/api/health")
async def health():
    tg_ok = bool(tg_manager.client and tg_manager.client.is_connected())
    return {"ok": True, "port": PORT, "telegram_connected": tg_ok, "albums": len(db.list_albums())}


@app.get("/api/network-info")
async def network_info(request: Request):
    tunnel_state = tunnel_manager.get_status()
    host = request.url.hostname or "127.0.0.1"
    if PUBLIC_URL_ENV:
        tunnel_state = {"status": "running", "public_url": PUBLIC_URL_ENV, "error": None}
    elif host not in ("127.0.0.1", "localhost", "0.0.0.0"):
        proto = request.headers.get("x-forwarded-proto", request.url.scheme or "https")
        port_part = f":{request.url.port}" if request.url.port and request.url.port not in (80, 443) else ""
        tunnel_state = {"status": "running", "public_url": f"{proto}://{host}{port_part}", "error": None}
    return {
        "local_url": f"http://127.0.0.1:{PORT}",
        "lan_url": f"http://{get_lan_ip()}:{PORT}",
        "port": PORT,
        "tunnel": tunnel_state,
    }


@app.get("/api/sync/export-bundle")
async def export_sync_bundle():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for fname in ("drive.db", "tele_drive.session", "gdrive_credentials.json", "gdrive_token.json"):
            p = db.DATA_DIR / fname
            if p.exists():
                zf.write(p, arcname=fname)
        if db.THUMBS_DIR.exists():
            for tf in db.THUMBS_DIR.iterdir():
                if tf.is_file():
                    zf.write(tf, arcname=f"thumbs/{tf.name}")
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="teledrive_sync_bundle.zip"'},
    )


@app.post("/api/sync/import-bundle")
async def import_sync_bundle(file: UploadFile = File(...)):
    db.ensure_dirs()
    raw = await file.read()
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            rel = Path(member.filename)
            if rel.is_absolute() or ".." in rel.parts:
                continue
            dest = db.DATA_DIR / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "wb") as out:
                out.write(zf.read(member))
    await tg_manager.init_if_configured()
    tg_manager.schedule_db_backup(delay_sec=2.0)
    return {"ok": True}


@app.get("/api/tunnel/status")
async def tunnel_status():
    return tunnel_manager.get_status()


@app.post("/api/tunnel/start")
async def tunnel_start():
    return await asyncio.to_thread(tunnel_manager.start, PORT)


@app.post("/api/tunnel/start-alt")
async def tunnel_start_alt():
    return await asyncio.to_thread(tunnel_manager.start_alt, PORT)


@app.post("/api/tunnel/stop")
async def tunnel_stop():
    return tunnel_manager.stop()


# ── Telegram Auth ─────────────────────────────────────────────────────────────

@app.get("/api/telegram/status")
async def telegram_status():
    return await tg_manager.get_status()


@app.post("/api/telegram/login")
async def telegram_login(req: LoginRequest):
    try:
        return await tg_manager.start_login(req.api_id, req.api_hash, req.phone)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/telegram/verify")
async def telegram_verify(req: VerifyRequest):
    try:
        return await tg_manager.verify_code(req.code, req.password)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/telegram/logout")
async def telegram_logout():
    await tg_manager.logout()
    return {"ok": True}


# ── Google Drive Thumbnail Storage ────────────────────────────────────────────

class GDriveConnectRequest(BaseModel):
    client_secrets_json: Optional[str] = None


@app.get("/api/gdrive/status")
async def gdrive_status():
    return {
        "connected": gdrive_manager.is_connected(),
        "has_credentials": gdrive_manager.has_client_secrets(),
    }


@app.post("/api/gdrive/connect")
async def gdrive_connect(req: GDriveConnectRequest):
    try:
        return await asyncio.to_thread(gdrive_manager.connect_interactive, req.client_secrets_json)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/gdrive/disconnect")
async def gdrive_disconnect():
    gdrive_manager.disconnect()
    return {"ok": True}


# ── Albums & Sets ─────────────────────────────────────────────────────────────

@app.get("/api/albums")
async def list_albums():
    return db.list_albums()


@app.post("/api/albums")
async def create_album(req: CreateAlbumRequest):
    if not req.title.strip():
        raise HTTPException(status_code=400, detail="Album title is required")
    res = db.create_album(
        title=req.title,
        subtitle=req.subtitle,
        event_date=req.event_date,
        photographer_name=req.photographer_name,
        share_pin=req.share_pin,
        allow_download=req.allow_download,
    )
    tg_manager.schedule_db_backup()
    return res


@app.get("/api/albums/{album_id}")
async def get_album(album_id: int):
    album = db.get_album(album_id)
    if not album:
        raise HTTPException(status_code=404, detail="Album not found")
    return album


@app.patch("/api/albums/{album_id}")
async def update_album(album_id: int, req: UpdateAlbumRequest):
    fields = {k: v for k, v in req.model_dump().items() if v is not None}
    if "allow_download" in fields:
        fields["allow_download"] = 1 if fields["allow_download"] else 0
    if "is_public" in fields:
        fields["is_public"] = 1 if fields["is_public"] else 0
    if "disable_right_click" in fields:
        fields["disable_right_click"] = 1 if fields["disable_right_click"] else 0
    album = db.update_album(album_id, fields)
    if not album:
        raise HTTPException(status_code=404, detail="Album not found")
    tg_manager.schedule_db_backup()
    return album


@app.delete("/api/albums/{album_id}")
async def delete_album(album_id: int):
    db.delete_album(album_id)
    tg_manager.schedule_db_backup()
    return {"ok": True}


@app.post("/api/albums/{album_id}/sets")
async def create_set(album_id: int, req: CreateSetRequest):
    if not req.name.strip():
        raise HTTPException(status_code=400, detail="Set name is required")
    res = db.create_album_set(album_id, req.name)
    tg_manager.schedule_db_backup()
    return res


# ── Media & Uploads ───────────────────────────────────────────────────────────

@app.get("/api/albums/{album_id}/media")
async def list_album_media(
    album_id: int,
    set_id: Optional[int] = None,
    favorites: bool = False,
):
    return db.list_media(album_id, set_id=set_id, favorites_only=favorites)


async def _run_upload_task(
    task_id: str,
    file_path: Path,
    filename: str,
    album_id: int,
    set_id: Optional[int],
    mime_type: Optional[str],
    cleanup_temp: bool = False,
):
    try:
        await tg_manager.upload_file_to_vault(
            task_id=task_id,
            file_path=file_path,
            filename=filename,
            album_id=album_id,
            set_id=set_id,
            mime_type=mime_type,
        )
    except Exception as e:
        logger.exception("Upload failed for %s: %s", filename, e)
        tg_manager.upload_tasks[task_id] = {
            **tg_manager.upload_tasks.get(task_id, {}),
            "task_id": task_id,
            "filename": filename,
            "status": "error",
            "error": str(e),
        }
    finally:
        if cleanup_temp and file_path.exists():
            file_path.unlink(missing_ok=True)


@app.post("/api/albums/{album_id}/upload-local")
async def upload_local_files(album_id: int, req: LocalUploadRequest):
    album = db.get_album(album_id)
    if not album:
        raise HTTPException(status_code=404, detail="Album not found")

    tasks = []
    for raw_path in req.file_paths:
        p = Path(raw_path)
        if not p.exists() or not p.is_file():
            continue
        task_id = uuid.uuid4().hex[:10]
        tg_manager.upload_tasks[task_id] = {
            "task_id": task_id,
            "filename": p.name,
            "status": "queued",
            "sent_bytes": 0,
            "total_bytes": p.stat().st_size,
            "progress": 0.0,
            "error": None,
        }
        asyncio.create_task(
            _run_upload_task(task_id, p, p.name, album_id, req.set_id, None, cleanup_temp=False)
        )
        tasks.append(task_id)

    return {"queued": len(tasks), "task_ids": tasks}


@app.post("/api/albums/{album_id}/upload")
async def upload_multipart_file(
    album_id: int,
    file: UploadFile = File(...),
    set_id: Optional[int] = Form(None),
):
    album = db.get_album(album_id)
    if not album:
        raise HTTPException(status_code=404, detail="Album not found")

    db.ensure_dirs()
    task_id = uuid.uuid4().hex[:10]
    tmp_path = db.CACHE_DIR / f"tmp_{task_id}_{file.filename}"
    with open(tmp_path, "wb") as out:
        shutil.copyfileobj(file.file, out)

    item = await tg_manager.upload_file_to_vault(
        task_id=task_id,
        file_path=tmp_path,
        filename=file.filename or "file",
        album_id=album_id,
        set_id=set_id,
        mime_type=file.content_type,
    )
    tmp_path.unlink(missing_ok=True)
    return item


@app.get("/api/uploads")
async def list_upload_tasks():
    return list(tg_manager.upload_tasks.values())


@app.get("/api/media/{item_id}/thumb")
async def get_thumbnail(item_id: int):
    item = db.get_media_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Media not found")
    thumb = item.get("thumb_path") or ""
    if thumb and Path(thumb).exists():
        return FileResponse(
            thumb,
            media_type="image/webp",
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )
    gd_id = item.get("gdrive_thumb_id") or ""
    if gd_id and gdrive_manager.is_connected():
        db.ensure_dirs()
        dest = db.THUMBS_DIR / f"gd_{item_id}.webp"
        ok = await asyncio.to_thread(gdrive_manager.download_thumbnail_to_cache, gd_id, dest)
        if ok and dest.exists():
            return FileResponse(
                dest,
                media_type="image/webp",
                headers={"Cache-Control": "public, max-age=31536000, immutable"},
            )
    resolved = await tg_manager.ensure_thumbnail(item)
    if resolved and resolved.exists():
        media_type = "image/webp" if resolved.suffix.lower() == ".webp" else (item.get("mime_type") or "image/jpeg")
        return FileResponse(
            resolved,
            media_type=media_type,
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )
    raise HTTPException(status_code=404, detail="Thumbnail not available")


@app.get("/api/media/{item_id}/stream")
async def stream_media(item_id: int, request: Request):
    item = db.get_media_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Media not found")

    total = item["size_bytes"]
    mime = item.get("mime_type") or "application/octet-stream"
    range_header = request.headers.get("range")

    if range_header and total > 0:
        # Parse "bytes=start-end"
        try:
            range_val = range_header.strip().lower().replace("bytes=", "")
            parts = range_val.split("-")
            start = int(parts[0]) if parts[0] else 0
            end = int(parts[1]) if len(parts) > 1 and parts[1] else total - 1
            end = min(end, total - 1)
            if start > end or start >= total:
                return Response(status_code=416)
            headers = {
                "Content-Range": f"bytes {start}-{end}/{total}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(end - start + 1),
            }
            return StreamingResponse(
                tg_manager.stream_media_chunks(item, start=start, end=end),
                status_code=206,
                media_type=mime,
                headers=headers,
            )
        except Exception:
            pass

    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(total),
    }
    return StreamingResponse(
        tg_manager.stream_media_chunks(item, start=0, end=None),
        media_type=mime,
        headers=headers,
    )


@app.get("/api/media/{item_id}/download")
async def download_media(item_id: int):
    item = db.get_media_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Media not found")
    safe_name = item["filename"].replace('"', "'")
    encoded_name = urllib.parse.quote(item["filename"])
    headers = {
        "Content-Disposition": f"attachment; filename=\"{safe_name}\"; filename*=UTF-8''{encoded_name}",
        "Content-Length": str(item["size_bytes"]),
    }
    return StreamingResponse(
        tg_manager.stream_media_chunks(item),
        media_type=item.get("mime_type") or "application/octet-stream",
        headers=headers,
    )


async def _build_album_zip_bytes(album_id: int, set_id: Optional[int] = None, favorites: bool = False) -> bytes:
    items = db.list_media(album_id, set_id=set_id, favorites_only=favorites)
    buf = io.BytesIO()
    used_names: Dict[str, int] = {}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
        for it in items:
            name = it["filename"]
            if name in used_names:
                used_names[name] += 1
                stem = Path(name).stem
                ext = Path(name).suffix
                name = f"{stem}_{used_names[name]}{ext}"
            else:
                used_names[name] = 0
            chunks = []
            async for chunk in tg_manager.stream_media_chunks(it):
                chunks.append(chunk)
            zf.writestr(name, b"".join(chunks))
    buf.seek(0)
    return buf.getvalue()


@app.get("/api/albums/{album_id}/download-zip")
async def download_album_zip(album_id: int, set_id: Optional[int] = None, favorites: bool = False):
    album = db.get_album(album_id)
    if not album:
        raise HTTPException(status_code=404, detail="Album not found")
    zip_bytes = await _build_album_zip_bytes(album_id, set_id=set_id, favorites=favorites)
    safe_title = "".join(c if c.isalnum() or c in " -_" else "_" for c in (album["title"] or "gallery")).strip() or "gallery"
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe_title}.zip"'},
    )


@app.get("/api/gallery/{slug}/download-zip")
async def download_gallery_zip(
    slug: str,
    set_id: Optional[int] = None,
    favorites: bool = False,
    ids: Optional[str] = None,
):
    album = db.get_album_by_slug(slug)
    if not album:
        raise HTTPException(status_code=404, detail="Gallery not found")
    if not album.get("allow_download", 1):
        raise HTTPException(status_code=403, detail="Downloads are disabled for this gallery")

    if ids:
        id_set = {int(x) for x in ids.split(",") if x.strip().isdigit()}
        items = [it for it in db.list_media(album["id"]) if it["id"] in id_set]
        buf = io.BytesIO()
        used_names: Dict[str, int] = {}
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
            for it in items:
                name = it["filename"]
                if name in used_names:
                    used_names[name] += 1
                    name = f"{Path(name).stem}_{used_names[name]}{Path(name).suffix}"
                else:
                    used_names[name] = 0
                chunks = []
                async for chunk in tg_manager.stream_media_chunks(it):
                    chunks.append(chunk)
                zf.writestr(name, b"".join(chunks))
        buf.seek(0)
        zip_bytes = buf.getvalue()
    else:
        zip_bytes = await _build_album_zip_bytes(album["id"], set_id=set_id, favorites=favorites)

    safe_title = "".join(c if c.isalnum() or c in " -_" else "_" for c in (album["title"] or "gallery")).strip() or "gallery"
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe_title}.zip"'},
    )


@app.post("/api/media/{item_id}/favorite")
async def toggle_media_favorite(item_id: int):
    updated = db.toggle_favorite(item_id, client=False)
    if not updated:
        raise HTTPException(status_code=404, detail="Media not found")
    tg_manager.schedule_db_backup()
    return updated


@app.delete("/api/media/{item_id}")
async def delete_media(item_id: int):
    item = db.get_media_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Media not found")
    await tg_manager.delete_from_telegram(
        item.get("telegram_chat_id"), item.get("telegram_message_id")
    )
    gd_id = item.get("gdrive_thumb_id") or ""
    if gd_id:
        await asyncio.to_thread(gdrive_manager.delete_thumbnail, gd_id)
    for path_key in ("thumb_path", "local_path"):
        p = item.get(path_key) or ""
        if p and Path(p).exists():
            Path(p).unlink(missing_ok=True)
    db.delete_media_item(item_id)
    tg_manager.schedule_db_backup()
    return {"ok": True}


# ── Pixieset-Style Client Web Gallery ─────────────────────────────────────────

@app.get("/gallery/{slug}", response_class=HTMLResponse)
async def view_client_gallery(slug: str, request: Request):
    album = db.get_album_by_slug(slug)
    if not album:
        raise HTTPException(status_code=404, detail="Gallery not found")
    pin = (album.get("share_pin") or "").strip()
    unlocked = True
    if pin:
        cookie_pin = request.cookies.get(f"teledrive_pin_{slug}", "")
        unlocked = cookie_pin == pin
    if unlocked:
        db.increment_album_views(album["id"])
    items = db.list_media(album["id"]) if unlocked else []
    return HTMLResponse(render_pixieset_gallery(album, items, unlocked=unlocked))


@app.post("/gallery/{slug}/unlock", response_class=HTMLResponse)
async def unlock_client_gallery(slug: str, pin: str = Form(...)):
    album = db.get_album_by_slug(slug)
    if not album:
        raise HTTPException(status_code=404, detail="Gallery not found")
    expected = (album.get("share_pin") or "").strip()
    if pin.strip() == expected:
        resp = RedirectResponse(url=f"/gallery/{slug}", status_code=303)
        resp.set_cookie(f"teledrive_pin_{slug}", expected, httponly=True, max_age=86400 * 7)
        return resp
    return HTMLResponse(render_pixieset_gallery(album, [], unlocked=False, pin_error=True))


@app.post("/api/gallery/{slug}/favorite/{item_id}")
async def client_toggle_favorite(slug: str, item_id: int):
    album = db.get_album_by_slug(slug)
    if not album:
        raise HTTPException(status_code=404, detail="Gallery not found")
    item = db.get_media_item(item_id)
    if not item or item["album_id"] != album["id"]:
        raise HTTPException(status_code=404, detail="Item not found in gallery")
    res = db.toggle_favorite(item_id, client=True)
    tg_manager.schedule_db_backup(delay_sec=5.0)
    return res


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=PORT, reload=False, log_config=None)
