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

    Stored keys are untrusted. Each path segment is sanitized, then the full
    path is resolved through symlinks and checked against the private media
    root before it is passed to a filesystem operation.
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

        # The media root contains private KYC and identity files. Restrict
        # traversal through the root itself, including pre-existing roots.
        try:
            os.chmod(base_path, 0o700)
        except OSError:
            # A read-only or externally-managed media root must still be
            # validated; filesystem permissions remain deployment-managed.
            pass
        return base_path

    def _validated_path(self, storage_key: str) -> tuple[str, str]:
        """
        Return (media_root, canonical_file_path) after validating both the key
        segments and the symlink-resolved full path. Keep the checked absolute
        path intact for the filesystem operation; do not split it again.
        """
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

        safe_parts = tuple(secure_filename(part) for part in supplied_parts)
        if (
            any(not part or part in {".", ".."} for part in supplied_parts)
            or any(
                not safe
                or safe != original
                or not self._KEY_COMPONENT.fullmatch(safe)
                or safe.endswith(".")
                for original, safe in zip(supplied_parts, safe_parts)
            )
        ):
            raise ValueError("Local media storage key contains an unsafe path component.")

        reserved_names = {"CON", "PRN", "AUX", "NUL"}
        for component in safe_parts:
            device_name = component.split(".", 1)[0].upper()
            if (
                device_name in reserved_names
                or (
                    len(device_name) == 4
                    and device_name[:3] in {"COM", "LPT"}
                    and device_name[3] in "123456789"
                )
            ):
                raise ValueError("Local media storage key uses a reserved device name.")

        base_path = self._get_base_path()
        try:
            # Pass the original untrusted key directly through Werkzeug's
            # path-containment guard. The per-component checks above enforce
            # the stricter filename policy for this storage namespace.
            safe_path = safe_join(base_path, storage_key)
            if safe_path is None:
                raise ValueError("Local media storage key is not a safe relative path.")
            full_path = os.path.normpath(os.path.realpath(safe_path))
        except (OSError, ValueError) as exc:
            raise ValueError("Local media storage key could not be safely resolved.") from exc

        # CodeQL's path-injection guard is intentionally applied to the
        # normalized real path before this exact value reaches open/stat/unlink.
        if not self._CANONICAL_PATH.fullmatch(full_path):
            raise ValueError("Resolved local media path contains unsafe characters.")

        # Match the canonical safe-root guard used by CodeQL's
        # py/path-injection guidance, then strengthen it with a separator
        # boundary and commonpath check to reject sibling-prefix paths.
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

        return base_path, full_path

    @staticmethod
    def _require_regular_file(file_descriptor: int) -> None:
        try:
            if not stat.S_ISREG(os.fstat(file_descriptor).st_mode):
                raise ValueError("Local media objects must be regular files.")
        except Exception:
            os.close(file_descriptor)
            raise

    def save(self, file_obj, storage_key: str, content_type: str) -> str:
        base_path, full_path = self._validated_path(storage_key)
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

        # Resolve again after creating the parent directory. The root is
        # private (0700), and O_NOFOLLOW prevents following a final symlink.
        base_path, full_path = self._validated_path(storage_key)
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

        base_path = self._get_base_path()
        relative_path = os.path.relpath(full_path, base_path)
        prefix = current_app.config.get("MEDIA_LOCAL_URL_PREFIX", "/media/files")
        return f"{prefix}/{relative_path.replace(os.sep, '/')}"

    def delete(self, storage_key: str) -> bool:
        base_path, full_path = self._validated_path(storage_key)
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
        base_path, full_path = self._validated_path(storage_key)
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
        base_path, full_path = self._validated_path(storage_key)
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
        base_path, full_path = self._validated_path(storage_key)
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
