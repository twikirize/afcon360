# app/media/storage/local.py

import os
import re
import shutil
import stat

from werkzeug.security import safe_join
from werkzeug.utils import secure_filename

from app.media.storage import StorageBackend


class LocalStorageBackend(StorageBackend):
    """
    Filesystem storage for local development.

    Stored keys are untrusted database values. Sanitize their filename
    components, use Werkzeug's safe_join to keep them relative to the media
    root, and resolve symlinks before every filesystem access.
    """

    _KEY_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,254}$")
    _CANONICAL_PATH = re.compile(r"^[\w\s./\\:-]+$")

    def _get_base_path(self) -> str:
        from flask import current_app

        configured_path = current_app.config.get(
            "MEDIA_LOCAL_PATH", "/tmp/afcon360_media"
        )
        configured_path = os.path.expanduser(os.fspath(configured_path))
        os.makedirs(configured_path, mode=0o700, exist_ok=True)

        base_path = os.path.normpath(os.path.realpath(configured_path))
        if os.path.dirname(base_path) == base_path:
            raise ValueError("The local media root cannot be a filesystem root.")
        if not self._CANONICAL_PATH.fullmatch(base_path):
            raise ValueError("The configured local media root contains unsafe characters.")

        # KYC and identity documents are private even when served through the
        # authenticated media route.
        try:
            os.chmod(base_path, 0o700)
        except OSError:
            # Read-only / externally-managed roots remain subject to deployment
            # permissions, but path validation is still enforced below.
            pass
        return base_path

    def _validate_storage_key(self, storage_key: str) -> tuple[str, ...]:
        """Validate all storage-key components without constructing a path."""
        if (
            not isinstance(storage_key, str)
            or not storage_key
            or len(storage_key) > 500
            or not storage_key.strip()
            or "\x00" in storage_key
            or "\\" in storage_key
            or storage_key.startswith("/")
        ):
            raise ValueError("Invalid local media storage key.")

        supplied_parts = storage_key.split("/")
        if len(supplied_parts) > 32:
            raise ValueError("Local media storage key contains too many components.")

        safe_parts = []
        reserved_names = {"CON", "PRN", "AUX", "NUL"}
        for component in supplied_parts:
            safe_component = secure_filename(component)
            if (
                not component
                or component in {".", ".."}
                or not safe_component
                or safe_component != component
                or not self._KEY_COMPONENT.fullmatch(safe_component)
                or safe_component.endswith(".")
            ):
                raise ValueError(
                    "Local media storage key contains an unsafe path component."
                )

            device_name = safe_component.split(".", 1)[0].upper()
            if (
                device_name in reserved_names
                or (
                    len(device_name) == 4
                    and device_name[:3] in {"COM", "LPT"}
                    and device_name[3] in "123456789"
                )
            ):
                raise ValueError("Local media storage key uses a reserved device name.")
            safe_parts.append(safe_component)

        return tuple(safe_parts)

    @staticmethod
    def _require_regular_file(file_descriptor: int) -> None:
        try:
            if not stat.S_ISREG(os.fstat(file_descriptor).st_mode):
                raise ValueError("Local media objects must be regular files.")
        except Exception:
            os.close(file_descriptor)
            raise

    def save(self, file_obj, storage_key: str, content_type: str) -> str:
        self._validate_storage_key(storage_key)
        base_path = self._get_base_path()
        safe_path = safe_join(base_path, storage_key)
        if safe_path is None:
            raise ValueError("Local media storage key is not a safe relative path.")
        full_path = os.path.normpath(os.path.realpath(safe_path))

        # Keep the root-containment proof next to the filesystem operation.
        if not full_path.startswith(base_path):
            raise ValueError("Local media storage key resolves outside the media root.")
        root_prefix = base_path + os.sep
        try:
            contained_root = os.path.commonpath((base_path, full_path))
        except ValueError as exc:
            raise ValueError(
                "Local media storage key resolves outside the media root."
            ) from exc
        if contained_root != base_path or not full_path.startswith(root_prefix):
            raise ValueError("Local media storage key resolves outside the media root.")

        os.makedirs(os.path.dirname(full_path), mode=0o700, exist_ok=True)

        # Re-resolve after directory creation before opening the file.
        safe_path = safe_join(base_path, storage_key)
        if safe_path is None:
            raise ValueError("Local media storage key is not a safe relative path.")
        full_path = os.path.normpath(os.path.realpath(safe_path))
        if not full_path.startswith(base_path):
            raise ValueError("Local media storage key resolves outside the media root.")
        root_prefix = base_path + os.sep
        try:
            contained_root = os.path.commonpath((base_path, full_path))
        except ValueError as exc:
            raise ValueError(
                "Local media storage key resolves outside the media root."
            ) from exc
        if contained_root != base_path or not full_path.startswith(root_prefix):
            raise ValueError("Local media storage key resolves outside the media root.")

        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        file_descriptor = os.open(full_path, flags, 0o600)
        self._require_regular_file(file_descriptor)
        with os.fdopen(file_descriptor, "wb") as destination:
            shutil.copyfileobj(file_obj, destination)

        from flask import current_app

        relative_path = os.path.relpath(full_path, base_path)
        prefix = current_app.config.get("MEDIA_LOCAL_URL_PREFIX", "/media/files")
        return f"{prefix}/{relative_path.replace(os.sep, '/')}"

    def delete(self, storage_key: str) -> bool:
        self._validate_storage_key(storage_key)
        base_path = self._get_base_path()
        safe_path = safe_join(base_path, storage_key)
        if safe_path is None:
            raise ValueError("Local media storage key is not a safe relative path.")
        full_path = os.path.normpath(os.path.realpath(safe_path))
        if not full_path.startswith(base_path):
            raise ValueError("Local media storage key resolves outside the media root.")
        root_prefix = base_path + os.sep
        try:
            contained_root = os.path.commonpath((base_path, full_path))
        except ValueError as exc:
            raise ValueError(
                "Local media storage key resolves outside the media root."
            ) from exc
        if contained_root != base_path or not full_path.startswith(root_prefix):
            raise ValueError("Local media storage key resolves outside the media root.")

        try:
            entry = os.stat(full_path, follow_symlinks=False)
        except FileNotFoundError:
            return True
        if stat.S_ISLNK(entry.st_mode):
            raise ValueError("Local media files cannot be symlinks.")
        if not stat.S_ISREG(entry.st_mode):
            raise ValueError("Only regular local media files can be deleted.")
        try:
            os.remove(full_path)
        except FileNotFoundError:
            pass
        return True

    def get_url(self, storage_key: str, expires_in: int = None) -> str:
        self._validate_storage_key(storage_key)
        base_path = self._get_base_path()
        safe_path = safe_join(base_path, storage_key)
        if safe_path is None:
            raise ValueError("Local media storage key is not a safe relative path.")
        full_path = os.path.normpath(os.path.realpath(safe_path))
        if not full_path.startswith(base_path):
            raise ValueError("Local media storage key resolves outside the media root.")
        root_prefix = base_path + os.sep
        try:
            contained_root = os.path.commonpath((base_path, full_path))
        except ValueError as exc:
            raise ValueError(
                "Local media storage key resolves outside the media root."
            ) from exc
        if contained_root != base_path or not full_path.startswith(root_prefix):
            raise ValueError("Local media storage key resolves outside the media root.")

        from flask import current_app

        relative_path = os.path.relpath(full_path, base_path)
        prefix = current_app.config.get("MEDIA_LOCAL_URL_PREFIX", "/media/files")
        return f"{prefix}/{relative_path.replace(os.sep, '/')}"

    def exists(self, storage_key: str) -> bool:
        self._validate_storage_key(storage_key)
        base_path = self._get_base_path()
        safe_path = safe_join(base_path, storage_key)
        if safe_path is None:
            raise ValueError("Local media storage key is not a safe relative path.")
        full_path = os.path.normpath(os.path.realpath(safe_path))
        if not full_path.startswith(base_path):
            raise ValueError("Local media storage key resolves outside the media root.")
        root_prefix = base_path + os.sep
        try:
            contained_root = os.path.commonpath((base_path, full_path))
        except ValueError as exc:
            raise ValueError(
                "Local media storage key resolves outside the media root."
            ) from exc
        if contained_root != base_path or not full_path.startswith(root_prefix):
            raise ValueError("Local media storage key resolves outside the media root.")

        try:
            entry = os.stat(full_path, follow_symlinks=False)
        except FileNotFoundError:
            return False
        if stat.S_ISLNK(entry.st_mode):
            raise ValueError("Local media files cannot be symlinks.")
        return stat.S_ISREG(entry.st_mode)

    def get_raw(self, storage_key: str):
        self._validate_storage_key(storage_key)
        base_path = self._get_base_path()
        safe_path = safe_join(base_path, storage_key)
        if safe_path is None:
            raise ValueError("Local media storage key is not a safe relative path.")
        full_path = os.path.normpath(os.path.realpath(safe_path))
        if not full_path.startswith(base_path):
            raise ValueError("Local media storage key resolves outside the media root.")
        root_prefix = base_path + os.sep
        try:
            contained_root = os.path.commonpath((base_path, full_path))
        except ValueError as exc:
            raise ValueError(
                "Local media storage key resolves outside the media root."
            ) from exc
        if contained_root != base_path or not full_path.startswith(root_prefix):
            raise ValueError("Local media storage key resolves outside the media root.")

        flags = os.O_RDONLY
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        file_descriptor = os.open(full_path, flags)
        self._require_regular_file(file_descriptor)
        return os.fdopen(file_descriptor, "rb")
