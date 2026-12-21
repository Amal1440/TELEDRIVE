import io
import logging
from pathlib import Path
from typing import Optional

from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

import db

logger = logging.getLogger("teledrive")

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
CREDS_PATH = db.DATA_DIR / "gdrive_credentials.json"
TOKEN_PATH = db.DATA_DIR / "gdrive_token.json"


class GoogleDriveManager:
    def __init__(self) -> None:
        self._service = None

    def _get_credentials(self) -> Optional[Credentials]:
        creds = None
        if TOKEN_PATH.exists():
            try:
                creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
            except Exception:
                creds = None
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(GoogleRequest())
                TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
            except Exception:
                creds = None
        return creds if (creds and creds.valid) else None

    def is_connected(self) -> bool:
        return self._get_credentials() is not None

    def has_client_secrets(self) -> bool:
        return CREDS_PATH.exists()

    def connect_interactive(self, client_secrets_json: Optional[str] = None) -> dict:
        db.ensure_dirs()
        if client_secrets_json:
            CREDS_PATH.write_text(client_secrets_json, encoding="utf-8")
        if not CREDS_PATH.exists():
            raise FileNotFoundError(
                "Please provide your Google OAuth Desktop credentials JSON first."
            )
        flow = InstalledAppFlow.from_client_secrets_file(str(CREDS_PATH), SCOPES)
        creds = flow.run_local_server(port=0, open_browser=True)
        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
        self._service = build("drive", "v3", credentials=creds, cache_discovery=False)
        folder_id = self.ensure_thumb_folder()
        return {"connected": True, "folder_id": folder_id}

    def disconnect(self) -> None:
        self._service = None
        if TOKEN_PATH.exists():
            TOKEN_PATH.unlink(missing_ok=True)
        db.set_setting("gdrive_folder_id", "")

    def _get_service(self):
        creds = self._get_credentials()
        if not creds:
            return None
        if self._service is None:
            self._service = build("drive", "v3", credentials=creds, cache_discovery=False)
        return self._service

    def ensure_thumb_folder(self) -> Optional[str]:
        svc = self._get_service()
        if not svc:
            return None
        saved = db.get_setting("gdrive_folder_id")
        if saved:
            return saved
        res = svc.files().list(
            q="name='TeleDrive Thumbnails' and mimeType='application/vnd.google-apps.folder' and trashed=false",
            fields="files(id, name)",
        ).execute()
        files = res.get("files", [])
        if files:
            fid = files[0]["id"]
        else:
            meta = {"name": "TeleDrive Thumbnails", "mimeType": "application/vnd.google-apps.folder"}
            created = svc.files().create(body=meta, fields="id").execute()
            fid = created["id"]
        db.set_setting("gdrive_folder_id", fid)
        return fid

    def upload_thumbnail(self, thumb_path: Path, display_name: str) -> str:
        svc = self._get_service()
        if not svc or not thumb_path.exists():
            return ""
        folder_id = self.ensure_thumb_folder()
        if not folder_id:
            return ""
        meta = {"name": display_name, "parents": [folder_id]}
        media = MediaFileUpload(str(thumb_path), mimetype="image/webp", resumable=False)
        created = svc.files().create(body=meta, media_body=media, fields="id").execute()
        file_id = created.get("id", "")
        logger.info("Uploaded thumbnail %s to Google Drive (id=%s)", display_name, file_id)
        return file_id

    def download_thumbnail_to_cache(self, file_id: str, dest_path: Path) -> bool:
        svc = self._get_service()
        if not svc or not file_id:
            return False
        try:
            request = svc.files().get_media(fileId=file_id)
            buf = io.BytesIO()
            downloader = MediaIoBaseDownload(buf, request)
            done = False
            while not done:
                _, done = downloader.next_chunk()
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_bytes(buf.getvalue())
            return True
        except Exception as e:
            logger.warning("Failed to fetch Google Drive thumbnail %s: %s", file_id, e)
            return False

    def delete_thumbnail(self, file_id: str) -> None:
        svc = self._get_service()
        if not svc or not file_id:
            return
        try:
            svc.files().delete(fileId=file_id).execute()
        except Exception:
            pass


gdrive_manager = GoogleDriveManager()
