# app/media/storage/local.py

import os
import shutil
from pathlib import Path, PureWindowsPath

from app.media.storage import StorageBackend


class LocalStorageBackend(StorageBackend):
    """
    Filesystem storage for local development.

    All storage keys are treated as untrusted input. Before any filesystem
    operation, resolve the key beneath the configured media root and reject
    absolute paths, traversal components, and symlink components.
    """

    def _get_base_path(self) -> Path:
        from flask import current_app

        configured_path = current_app.config.get(
            'MEDIA_LOCAL_PATH', '/tmp/afcon360_media'
        )
        base_path = Path(configured_path).expanduser()
        base_path.mkdir(parents=True, exist_ok=True)
        return base_path.resolve(strict=True)

    def _resolve_storage_path(self, storage_key: str) -> Path:
        """
        Resolve a media key to a path confined to MEDIA_LOCAL_PATH.

        Media keys may contain normal nested POSIX path components (for
        example, kyc/<user-uuid>/raw/document.pdf), but may never select an
        absolute path, a parent directory, a Windows drive/UNC path, or a
        symlink. Path.resolve canonicalizes existing filesystem links before
        the containment check, while the explicit component check also
        rejects links that happen to point back inside the media root.
        """
        if (
            not isinstance(storage_key, str)
            or not storage_key
            or not storage_key.strip()
            or '\x00' in storage_key
            or '\\' in storage_key
        ):
            raise ValueError("Invalid local media storage key.")

        relative_key = Path(storage_key)
        windows_key = PureWindowsPath(storage_key)
        if (
            relative_key.is_absolute()
            or windows_key.is_absolute()
            or bool(windows_key.drive)
            or not relative_key.parts
            or any(part == ".." for part in relative_key.parts)
        ):
            raise ValueError("Local media storage key must be a safe relative path.")

        base_path = self._get_base_path()
        try:
            resolved_path = (base_path / relative_key).resolve(strict=False)
            resolved_path.relative_to(base_path)
        except (OSError, RuntimeError, ValueError) as exc:
            raise ValueError(
                "Local media storage key resolves outside the media directory."
            ) from exc

        # Do not allow a stored key to traverse a symlink, even one that
        # currently resolves to a location inside the media root.
        current_path = base_path
        for part in relative_key.parts:
            current_path = current_path / part
            try:
                if current_path.is_symlink():
                    raise ValueError(
                        "Symlinks are not permitted in local media storage paths."
                    )
            except OSError as exc:
                raise ValueError("Local media storage path could not be validated.") from exc

        return resolved_path

    def save(self, file_obj, storage_key: str, content_type: str) -> str:
        full_path = self._resolve_storage_path(storage_key)
        full_path.parent.mkdir(parents=True, exist_ok=True)

        # Revalidate after creating parent directories, and use O_NOFOLLOW
        # where available so an existing final-component symlink cannot be
        # followed if it is swapped in immediately before opening the file.
        full_path = self._resolve_storage_path(storage_key)
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        flags |= getattr(os, "O_NOFOLLOW", 0)
        file_descriptor = os.open(str(full_path), flags, 0o600)
        with os.fdopen(file_descriptor, "wb") as destination:
            shutil.copyfileobj(file_obj, destination)

        from flask import current_app

        prefix = current_app.config.get('MEDIA_LOCAL_URL_PREFIX', '/media/files')
        return f"{prefix}/{storage_key}"

    def delete(self, storage_key: str) -> bool:
        full_path = self._resolve_storage_path(storage_key)
        try:
            full_path.unlink()
        except FileNotFoundError:
            pass
        return True

    def get_url(self, storage_key: str, expires_in: int = None) -> str:
        # URL generation must apply the same key validation as file access.
        self._resolve_storage_path(storage_key)
        from flask import current_app

        prefix = current_app.config.get('MEDIA_LOCAL_URL_PREFIX', '/media/files')
        return f"{prefix}/{storage_key}"

    def exists(self, storage_key: str) -> bool:
        full_path = self._resolve_storage_path(storage_key)
        return full_path.exists()

    def get_raw(self, storage_key: str):
        full_path = self._resolve_storage_path(storage_key)
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        file_descriptor = os.open(str(full_path), flags)
        return os.fdopen(file_descriptor, "rb")
