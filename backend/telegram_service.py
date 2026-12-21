import asyncio
import base64
import io
import json
import logging
import mimetypes
import os
import shutil
import subprocess
import uuid
import zipfile
from pathlib import Path
from typing import Any, AsyncGenerator, Callable, Dict, Optional, Tuple

from PIL import Image, ImageOps
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError
from telethon.tl.functions.channels import CreateChannelRequest
from telethon.tl.types import Channel

import db
from gdrive_service import gdrive_manager

logger = logging.getLogger("teledrive")

SESSION_PATH = str(db.DATA_DIR / "tele_drive")

PHOTO_EXTS = {
    ".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif",
    ".bmp", ".tiff", ".tif", ".gif", ".dng", ".cr2", ".cr3", ".nef", ".arw", ".raf"
}
VIDEO_EXTS = {
    ".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".mts", ".3gp"
}


def classify_media(filename: str, mime_type: Optional[str] = None) -> Tuple[str, str]:
    ext = Path(filename).suffix.lower()
    guessed_mime, _ = mimetypes.guess_type(filename)
    mime = mime_type or guessed_mime or "application/octet-stream"
    if ext in PHOTO_EXTS or mime.startswith("image/"):
        return "photo", mime
    if ext in VIDEO_EXTS or mime.startswith("video/"):
        return "video", mime
    return "other", mime


def generate_thumbnail(src_path: Path, media_type: str, item_uuid: str) -> Tuple[str, int, int, float]:
    """Generate a lightweight WebP thumbnail and return (thumb_path, width, height, duration)."""
    db.ensure_dirs()
    thumb_file = db.THUMBS_DIR / f"{item_uuid}.webp"
    width, height, duration = 0, 0, 0.0

    if media_type == "photo":
        try:
            with Image.open(src_path) as img:
                img = ImageOps.exif_transpose(img)
                width, height = img.size
                thumb = img.copy()
                thumb.thumbnail((900, 900), Image.Resampling.LANCZOS)
                if thumb.mode not in ("RGB", "RGBA"):
                    thumb = thumb.convert("RGB")
                thumb.save(thumb_file, "WEBP", quality=82)
                return str(thumb_file), width, height, 0.0
        except Exception:
            return "", 0, 0, 0.0

    if media_type == "video":
        ffmpeg = shutil.which("ffmpeg")
        ffprobe = shutil.which("ffprobe")
        if ffprobe:
            try:
                out = subprocess.check_output(
                    [
                        ffprobe, "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream=width,height:format=duration",
                        "-of", "json", str(src_path),
                    ],
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                )
                info = json.loads(out.decode("utf-8", errors="ignore"))
                streams = info.get("streams") or []
                if streams:
                    width = int(streams[0].get("width") or 0)
                    height = int(streams[0].get("height") or 0)
                fmt = info.get("format") or {}
                duration = float(fmt.get("duration") or 0.0)
            except Exception:
                pass
        if ffmpeg:
            try:
                tmp_jpg = db.THUMBS_DIR / f"{item_uuid}_tmp.jpg"
                subprocess.run(
                    [
                        ffmpeg, "-y", "-ss", "00:00:01", "-i", str(src_path),
                        "-vframes", "1", "-vf", "scale=900:-1", str(tmp_jpg),
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                )
                if tmp_jpg.exists():
                    with Image.open(tmp_jpg) as img:
                        if width == 0 or height == 0:
                            width, height = img.size
                        img.save(thumb_file, "WEBP", quality=82)
                    tmp_jpg.unlink(missing_ok=True)
                    return str(thumb_file), width, height, duration
            except Exception:
                pass
    return "", width, height, duration


class TelegramManager:
    def __init__(self) -> None:
        self.client: Optional[TelegramClient] = None
        self._lock = asyncio.Lock()
        self._pending_phone: Optional[str] = None
        self._pending_hash: Optional[str] = None
        self.upload_tasks: Dict[str, Dict[str, Any]] = {}
        self._backup_task: Optional[asyncio.Task] = None

    def bootstrap_from_env(self) -> None:
        """Restore Telegram session and settings from environment variables if missing locally."""
        db.ensure_dirs()
        session_b64 = os.environ.get("TELEDRIVE_SESSION_B64", "").strip()
        session_file = Path(SESSION_PATH + ".session")
        if session_b64 and not session_file.exists():
            try:
                session_file.write_bytes(base64.b64decode(session_b64))
                logger.info("Restored Telegram session from TELEDRIVE_SESSION_B64")
            except Exception as e:
                logger.warning("Failed to decode TELEDRIVE_SESSION_B64: %s", e)

        env_map = {
            "api_id": "TELEDRIVE_API_ID",
            "api_hash": "TELEDRIVE_API_HASH",
            "vault_channel_id": "TELEDRIVE_VAULT_CHANNEL_ID",
        }
        for db_key, env_key in env_map.items():
            val = os.environ.get(env_key, "").strip()
            if val and not db.get_setting(db_key):
                db.set_setting(db_key, val)

    async def init_if_configured(self) -> None:
        self.bootstrap_from_env()
        api_id = db.get_setting("api_id")
        api_hash = db.get_setting("api_hash")
        if api_id and api_hash:
            try:
                client = await self._ensure_client(int(api_id), api_hash)
                if await client.is_user_authorized() and not db.list_albums():
                    await self.restore_db_from_telegram()
            except Exception as e:
                logger.warning("init_if_configured error: %s", e)

    async def restore_db_from_telegram(self) -> bool:
        """Restore drive.db and thumbnails from the latest #teledrive_db_backup in Saved Messages."""
        if not self.client or not await self.client.is_user_authorized():
            return False
        try:
            async for msg in self.client.iter_messages("me", search="#teledrive_db_backup", limit=5):
                if msg.document:
                    raw = await self.client.download_media(msg, file=bytes)
                    if not raw:
                        continue
                    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
                        for member in zf.infolist():
                            if member.is_dir():
                                continue
                            rel = Path(member.filename)
                            if rel.is_absolute() or ".." in rel.parts:
                                continue
                            dest = db.DATA_DIR / rel
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            dest.write_bytes(zf.read(member))
                    logger.info("Restored drive.db and thumbnails from Telegram Saved Messages backup")
                    return True
        except Exception as e:
            logger.warning("restore_db_from_telegram failed: %s", e)
        return False

    async def backup_db_to_telegram(self) -> bool:
        """Back up drive.db and thumbnails to Telegram Saved Messages so Render restarts keep all data."""
        if not self.client or not await self.client.is_user_authorized():
            return False
        try:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                if db.DB_PATH.exists():
                    zf.write(db.DB_PATH, arcname="drive.db")
                if db.THUMBS_DIR.exists():
                    for tf in db.THUMBS_DIR.iterdir():
                        if tf.is_file():
                            zf.write(tf, arcname=f"thumbs/{tf.name}")
            buf.seek(0)
            buf.name = "teledrive_db_backup.zip"

            old_ids = []
            async for msg in self.client.iter_messages("me", search="#teledrive_db_backup", limit=10):
                old_ids.append(msg.id)

            await self.client.send_file(
                "me",
                buf,
                caption="#teledrive_db_backup",
                force_document=True,
            )
            if old_ids:
                await self.client.delete_messages("me", old_ids)
            logger.info("Backed up drive.db + thumbnails to Telegram Saved Messages")
            return True
        except Exception as e:
            logger.warning("backup_db_to_telegram failed: %s", e)
            return False

    def schedule_db_backup(self, delay_sec: float = 5.0) -> None:
        """Debounced background backup of drive.db + thumbnails to Telegram."""
        if self._backup_task and not self._backup_task.done():
            self._backup_task.cancel()

        async def _delayed():
            await asyncio.sleep(delay_sec)
            await self.backup_db_to_telegram()

        try:
            self._backup_task = asyncio.create_task(_delayed())
        except RuntimeError:
            pass

    async def _ensure_client(self, api_id: int, api_hash: str) -> TelegramClient:
        async with self._lock:
            if self.client is not None:
                if not self.client.is_connected():
                    await self.client.connect()
                return self.client
            db.ensure_dirs()
            client = TelegramClient(SESSION_PATH, api_id, api_hash)
            await client.connect()
            self.client = client
            return client

    async def get_status(self) -> Dict[str, Any]:
        api_id = db.get_setting("api_id")
        api_hash = db.get_setting("api_hash")
        vault_id = db.get_setting("vault_channel_id")
        if not api_id or not api_hash:
            return {
                "configured": False,
                "authorized": False,
                "user": None,
                "vault_channel_id": None,
            }
        try:
            client = await self._ensure_client(int(api_id), api_hash)
            authorized = await client.is_user_authorized()
            user_info = None
            if authorized:
                me = await client.get_me()
                user_info = {
                    "id": me.id,
                    "first_name": me.first_name or "",
                    "last_name": me.last_name or "",
                    "username": me.username or "",
                    "phone": me.phone or "",
                }
            return {
                "configured": True,
                "authorized": authorized,
                "user": user_info,
                "vault_channel_id": int(vault_id) if vault_id else None,
            }
        except Exception as e:
            return {
                "configured": True,
                "authorized": False,
                "user": None,
                "error": str(e),
                "vault_channel_id": int(vault_id) if vault_id else None,
            }

    async def start_login(self, api_id: int, api_hash: str, phone: str) -> Dict[str, Any]:
        db.set_setting("api_id", str(api_id))
        db.set_setting("api_hash", api_hash.strip())
        if self.client is not None:
            try:
                await self.client.disconnect()
            except Exception:
                pass
            self.client = None

        client = await self._ensure_client(api_id, api_hash.strip())
        try:
            if await client.is_user_authorized():
                await self.ensure_vault_channel()
                return {"status": "authorized"}
        except Exception:
            await self.logout()
            client = await self._ensure_client(api_id, api_hash.strip())

        sent = await client.send_code_request(phone.strip())
        self._pending_phone = phone.strip()
        self._pending_hash = sent.phone_code_hash
        return {"status": "code_sent", "phone": self._pending_phone}

    async def verify_code(self, code: str, password: Optional[str] = None) -> Dict[str, Any]:
        if not self.client:
            raise RuntimeError("Telegram client not initialized")
        try:
            if self._pending_phone and code:
                await self.client.sign_in(
                    phone=self._pending_phone,
                    code=code.strip(),
                    phone_code_hash=self._pending_hash,
                )
            elif password:
                await self.client.sign_in(password=password)
        except SessionPasswordNeededError:
            if password:
                await self.client.sign_in(password=password)
            else:
                return {"status": "2fa_required"}

        await self.ensure_vault_channel()
        return {"status": "authorized"}

    async def logout(self) -> None:
        if self.client:
            try:
                await self.client.log_out()
            except Exception:
                pass
            try:
                await self.client.disconnect()
            except Exception:
                pass
            try:
                self.client.session.close()
            except Exception:
                pass
            self.client = None
        for suffix in (".session", ".session-journal"):
            p = Path(SESSION_PATH + suffix)
            if p.exists():
                try:
                    p.unlink(missing_ok=True)
                except Exception:
                    pass
        db.set_setting("vault_channel_id", "")

    async def ensure_vault_channel(self) -> int:
        if not self.client or not await self.client.is_user_authorized():
            raise RuntimeError("Telegram is not authorized")

        existing = db.get_setting("vault_channel_id")
        if existing:
            try:
                cid = int(existing)
                await self.client.get_entity(cid)
                return cid
            except Exception:
                pass

        # Look for an existing "TeleDrive Vault" private channel
        async for dialog in self.client.iter_dialogs(limit=50):
            if dialog.name == "TeleDrive Vault" and isinstance(dialog.entity, Channel):
                db.set_setting("vault_channel_id", str(dialog.id))
                return dialog.id

        # Create a new private channel for unlimited photo/video storage
        res = await self.client(
            CreateChannelRequest(
                title="TeleDrive Vault",
                about="Private unlimited storage vault for TeleDrive Studio",
                megagroup=False,
            )
        )
        channel = res.chats[0]
        # Telethon channel dialog id is -100<channel.id>
        peer_id = int(f"-100{channel.id}")
        db.set_setting("vault_channel_id", str(peer_id))
        return peer_id

    async def upload_file_to_vault(
        self,
        task_id: str,
        file_path: Path,
        filename: str,
        album_id: int,
        set_id: Optional[int],
        mime_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        media_type, resolved_mime = classify_media(filename, mime_type)
        size_bytes = file_path.stat().st_size
        item_uuid = uuid.uuid4().hex[:12]

        self.upload_tasks[task_id] = {
            "task_id": task_id,
            "filename": filename,
            "status": "processing",
            "sent_bytes": 0,
            "total_bytes": size_bytes,
            "progress": 0.0,
            "error": None,
        }

        thumb_path, width, height, duration = await asyncio.to_thread(
            generate_thumbnail, file_path, media_type, item_uuid
        )

        gdrive_thumb_id = ""
        if thumb_path and gdrive_manager.is_connected():
            try:
                gdrive_thumb_id = await asyncio.to_thread(
                    gdrive_manager.upload_thumbnail,
                    Path(thumb_path),
                    f"{album_id}_{item_uuid}.webp",
                )
            except Exception as e:
                logger.warning("Google Drive thumbnail upload skipped: %s", e)

        # Copy to local cache so immediate Pixieset viewing works even before/during cloud sync
        cached_path = db.CACHE_DIR / f"{item_uuid}_{filename}"
        await asyncio.to_thread(shutil.copy2, file_path, cached_path)

        chat_id: Optional[int] = None
        message_id: Optional[int] = None

        await self.init_if_configured()
        authorized = self.client is not None and await self.client.is_user_authorized()
        if authorized and self.client is not None:
            self.upload_tasks[task_id]["status"] = "uploading"
            chat_id = await self.ensure_vault_channel()
            entity = await self.client.get_entity(chat_id)

            def progress_cb(sent: int, total: int) -> None:
                self.upload_tasks[task_id]["sent_bytes"] = sent
                self.upload_tasks[task_id]["total_bytes"] = total or size_bytes
                self.upload_tasks[task_id]["progress"] = round((sent / max(total or size_bytes, 1)) * 100, 1)

            album = db.get_album(album_id)
            album_title = album["title"] if album else f"Album #{album_id}"
            caption = f"TeleDrive | {album_title} | {filename}"

            logger.info("Uploading %s (%d bytes) to Telegram channel %s", filename, size_bytes, chat_id)
            # force_document=True preserves 100% original resolution & RAW/4K quality
            msg = await self.client.send_file(
                entity,
                str(file_path),
                caption=caption,
                force_document=True,
                progress_callback=progress_cb,
            )
            message_id = msg.id
            logger.info("Uploaded %s -> message_id=%s", filename, message_id)
        else:
            logger.warning("Telegram not authorized; saving %s locally only", filename)
            # Local-only mode fallback if Telegram isn't connected yet
            self.upload_tasks[task_id]["progress"] = 100.0

        item = db.add_media_item(
            album_id=album_id,
            set_id=set_id,
            filename=filename,
            mime_type=resolved_mime,
            media_type=media_type,
            size_bytes=size_bytes,
            width=width,
            height=height,
            duration_sec=duration,
            telegram_chat_id=chat_id,
            telegram_message_id=message_id,
            thumb_path=thumb_path,
            gdrive_thumb_id=gdrive_thumb_id,
            local_path=str(cached_path),
        )

        self.upload_tasks[task_id]["status"] = "done"
        self.upload_tasks[task_id]["progress"] = 100.0
        self.upload_tasks[task_id]["item"] = item
        return item

    async def delete_from_telegram(self, chat_id: Optional[int], message_id: Optional[int]) -> None:
        if not chat_id or not message_id or not self.client:
            return
        try:
            if await self.client.is_user_authorized():
                entity = await self.client.get_entity(chat_id)
                await self.client.delete_messages(entity, [message_id])
        except Exception:
            pass

    async def ensure_thumbnail(self, item: Dict[str, Any]) -> Optional[Path]:
        """Resolve thumbnail cross-platform or generate/cache it from Telegram if missing."""
        thumb = item.get("thumb_path") or ""
        if thumb:
            p = Path(thumb)
            if p.exists():
                return p
            # Handle Windows paths stored in drive.db when running on Linux (Render)
            alt = db.THUMBS_DIR / Path(thumb.replace("\\", "/")).name
            if alt.exists():
                return alt

        local = item.get("local_path") or ""
        if local:
            lp = Path(local)
            if lp.exists() and item.get("media_type") == "photo":
                return lp

        chat_id = item.get("telegram_chat_id")
        msg_id = item.get("telegram_message_id")
        if not chat_id or not msg_id:
            return None

        if not self.client:
            await self.init_if_configured()
        if not self.client or not await self.client.is_user_authorized():
            return None

        try:
            entity = await self.client.get_entity(chat_id)
            msg = await self.client.get_messages(entity, ids=msg_id)
            if not msg or not msg.media:
                return None

            db.ensure_dirs()
            ext = Path(item.get("filename") or "file.bin").suffix or ".bin"
            cache_file = db.CACHE_DIR / f"tg_{item['id']}{ext}"
            if not cache_file.exists():
                await self.client.download_media(msg.media, file=str(cache_file))
            if cache_file.exists():
                thumb_path, _, _, _ = generate_thumbnail(
                    cache_file, item.get("media_type") or "photo", f"tg_{item['id']}"
                )
                if thumb_path and Path(thumb_path).exists():
                    return Path(thumb_path)
                if item.get("media_type") == "photo":
                    return cache_file
        except Exception as e:
            logger.warning("ensure_thumbnail failed for item %s: %s", item.get("id"), e)
        return None

    async def stream_media_chunks(
        self,
        item: Dict[str, Any],
        start: int = 0,
        end: Optional[int] = None,
    ) -> AsyncGenerator[bytes, None]:
        local_path = item.get("local_path") or ""
        if local_path and Path(local_path).exists():
            total = Path(local_path).stat().st_size
            actual_end = end if end is not None else total - 1
            remaining = actual_end - start + 1
            with open(local_path, "rb") as f:
                f.seek(start)
                while remaining > 0:
                    chunk = f.read(min(256 * 1024, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk
            return

        chat_id = item.get("telegram_chat_id")
        msg_id = item.get("telegram_message_id")
        if not self.client:
            await self.init_if_configured()
        if not chat_id or not msg_id or not self.client:
            raise FileNotFoundError("Media is neither cached locally nor linked to Telegram.")

        entity = await self.client.get_entity(chat_id)
        msg = await self.client.get_messages(entity, ids=msg_id)
        if not msg or not msg.media:
            raise FileNotFoundError("Telegram message not found.")

        length = (end - start + 1) if end is not None else None
        bytes_sent = 0
        async for chunk in self.client.iter_download(msg.media, offset=start, request_size=256 * 1024):
            if length is not None and bytes_sent + len(chunk) > length:
                yield chunk[: length - bytes_sent]
                break
            bytes_sent += len(chunk)
            yield chunk
            if length is not None and bytes_sent >= length:
                break


tg_manager = TelegramManager()
