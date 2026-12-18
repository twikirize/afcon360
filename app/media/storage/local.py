# app/media/storage/local.py

import errno
import os
import shutil
import stat
from pathlib import Path

from werkzeug.utils import secure_filename

from app.media.storage import StorageBackend


class LocalStorageBackend(StorageBackend):
    """
    Filesystem storage for local development.

    Storage keys are untrusted database values. Validate each path component,
    then use directory file descriptors and O_NOFOLLOW on POSIX so a key cannot
    escape MEDIA_LOCAL_PATH through traversal or a symlinked parent directory.
    """

    def _get_base_path(self) -> Path:
        from flask import current_app

        configured_path = current_app.config.get(
            "MEDIA_LOCAL_PATH", "/tmp/afcon360_media"
        )
        base_path = Path(configured_path).expanduser()
        base_path.mkdir(mode=0o700, parents=True, exist_ok=True)
        resolved = base_path.resolve(strict=True)
        if resolved == Path(resolved.anchor):
            raise ValueError("The local media root cannot be the filesystem root.")
        return resolved

    @staticmethod
    def _storage_parts(storage_key: str) -> tuple[str, ...]:
        """
        Return validated POSIX path components.

        Existing media keys are generated from module names, public IDs, chunk
        indexes, hashes, and Werkzeug-secured filenames. Requiring every
        component to already equal secure_filename(component) preserves those
        keys while rejecting separators, traversal, control characters,
        URL metacharacters, and platform-specific path syntax.
        """
        if (
            not isinstance(storage_key, str)
            or not storage_key
            or len(storage_key) > 500
            or not storage_key.strip()
            or "\x00" in storage_key
            or "\\" in storage_key
        ):
            raise ValueError("Invalid local media storage key.")

        components = storage_key.split("/")
        if len(components) > 32 or any(not component for component in components):
            raise ValueError("Local media storage key must be a non-empty relative path.")

        safe_components = tuple(secure_filename(component) for component in components)
        reserved_windows_names = {"CON", "PRN", "AUX", "NUL"}
        for original, safe in zip(components, safe_components):
            device_name = original.split(".", 1)[0].upper()
            is_reserved_device = (
                device_name in reserved_windows_names
                or (
                    len(device_name) == 4
                    and device_name[:3] in {"COM", "LPT"}
                    and device_name[3] in "123456789"
                )
            )
            if (
                original in {".", ".."}
                or not safe
                or safe != original
                or original.endswith(".")
                or len(os.fsencode(safe)) > 255
                or is_reserved_device
            ):
                raise ValueError(
                    "Local media storage key contains an unsafe path component."
                )

        return safe_components

    @staticmethod
    def _supports_secure_dir_fd() -> bool:
        required_functions = (os.open, os.mkdir, os.stat, os.unlink)
        return (
            os.name == "posix"
            and hasattr(os, "O_DIRECTORY")
            and hasattr(os, "O_NOFOLLOW")
            and all(function in os.supports_dir_fd for function in required_functions)
            and os.stat in os.supports_follow_symlinks
        )

    @staticmethod
    def _directory_flags() -> int:
        return (
            os.O_RDONLY
            | os.O_DIRECTORY
            | os.O_NOFOLLOW
            | getattr(os, "O_CLOEXEC", 0)
        )

    def _open_parent_directory(
        self, components: tuple[str, ...], *, create: bool
    ) -> tuple[int, str]:
        """
        Open the key's parent directory without following any symlink.

        Each component is opened relative to the already-open parent descriptor.
        This avoids the check-then-open race caused by validating a resolved
        string path and later reopening that path from the filesystem root.
        """
        directory_fd = os.open(
            str(self._get_base_path()), self._directory_flags()
        )
        try:
            for component in components[:-1]:
                try:
                    child_fd = os.open(
                        component,
                        self._directory_flags(),
                        dir_fd=directory_fd,
                    )
                except FileNotFoundError:
                    if not create:
                        raise
                    try:
                        os.mkdir(component, mode=0o700, dir_fd=directory_fd)
                    except FileExistsError:
                        # Re-open with O_NOFOLLOW below; a concurrently-created
                        # symlink or non-directory is rejected there.
                        pass
                    child_fd = os.open(
                        component,
                        self._directory_flags(),
                        dir_fd=directory_fd,
                    )
                except OSError as exc:
                    if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                        raise ValueError(
                            "Local media storage paths cannot contain symlinks or files."
                        ) from exc
                    raise

                os.close(directory_fd)
                directory_fd = child_fd

            return directory_fd, components[-1]
        except Exception:
            os.close(directory_fd)
            raise

    @staticmethod
    def _fallback_parent_path(
        root: Path, components: tuple[str, ...], *, create: bool
    ) -> tuple[Path, Path]:
        """
        Best-effort portable fallback for platforms without POSIX dir_fd APIs.

        The supported production/Linux path uses directory descriptors above.
        This fallback still rejects traversal and existing symlink/junction
        components and re-checks containment immediately before file access.
        """
        current = root
        for component in components[:-1]:
            candidate = current / component
            is_junction = getattr(candidate, "is_junction", None)
            if candidate.is_symlink() or (is_junction and is_junction()):
                raise ValueError("Local media storage paths cannot contain symlinks.")
            if create:
                try:
                    candidate.mkdir(mode=0o700)
                except FileExistsError:
                    pass
            elif not candidate.exists():
                raise FileNotFoundError(str(candidate))
            if not candidate.is_dir():
                raise ValueError("Local media parent path is not a directory.")
            current = candidate.resolve(strict=True)
            try:
                current.relative_to(root)
            except ValueError as exc:
                raise ValueError(
                    "Local media storage key resolves outside the media directory."
                ) from exc

        leaf = current / components[-1]
        is_junction = getattr(leaf, "is_junction", None)
        if leaf.is_symlink() or (is_junction and is_junction()):
            raise ValueError("Local media storage paths cannot contain symlinks.")
        try:
            leaf.resolve(strict=False).relative_to(root)
        except ValueError as exc:
            raise ValueError(
                "Local media storage key resolves outside the media directory."
            ) from exc
        return current, leaf

    @staticmethod
    def _require_regular_file(file_descriptor: int) -> None:
        try:
            if not stat.S_ISREG(os.fstat(file_descriptor).st_mode):
                raise ValueError("Local media objects must be regular files.")
        except Exception:
            os.close(file_descriptor)
            raise

    def _open_leaf(
        self,
        components: tuple[str, ...],
        flags: int,
        *,
        create_parents: bool = False,
        mode: int = 0o600,
    ) -> int:
        if self._supports_secure_dir_fd():
            parent_fd, leaf_name = self._open_parent_directory(
                components, create=create_parents
            )
            try:
                try:
                    file_descriptor = os.open(
                        leaf_name,
                        flags | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
                        | getattr(os, "O_NONBLOCK", 0),
                        mode,
                        dir_fd=parent_fd,
                    )
                except OSError as exc:
                    if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                        raise ValueError(
                            "Local media files cannot be symlinks or directories."
                        ) from exc
                    raise
            finally:
                os.close(parent_fd)
        else:
            root = self._get_base_path()
            _, leaf_path = self._fallback_parent_path(
                root, components, create=create_parents
            )
            if leaf_path.is_symlink():
                raise ValueError("Local media files cannot be symlinks.")
            file_descriptor = os.open(
                str(leaf_path),
                flags
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_NONBLOCK", 0),
                mode,
            )

        self._require_regular_file(file_descriptor)
        return file_descriptor

    def save(self, file_obj, storage_key: str, content_type: str) -> str:
        components = self._storage_parts(storage_key)
        file_descriptor = self._open_leaf(
            components,
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
            create_parents=True,
        )
        with os.fdopen(file_descriptor, "wb") as destination:
            shutil.copyfileobj(file_obj, destination)

        from flask import current_app

        prefix = current_app.config.get("MEDIA_LOCAL_URL_PREFIX", "/media/files")
        return f"{prefix}/{'/'.join(components)}"

    def delete(self, storage_key: str) -> bool:
        components = self._storage_parts(storage_key)
        if self._supports_secure_dir_fd():
            try:
                parent_fd, leaf_name = self._open_parent_directory(
                    components, create=False
                )
            except FileNotFoundError:
                return True
            try:
                try:
                    entry = os.stat(
                        leaf_name, dir_fd=parent_fd, follow_symlinks=False
                    )
                except FileNotFoundError:
                    return True
                if stat.S_ISLNK(entry.st_mode):
                    raise ValueError("Local media files cannot be symlinks.")
                if not stat.S_ISREG(entry.st_mode):
                    raise ValueError("Only regular local media files can be deleted.")
                try:
                    os.unlink(leaf_name, dir_fd=parent_fd)
                except FileNotFoundError:
                    pass
            finally:
                os.close(parent_fd)
            return True

        root = self._get_base_path()
        try:
            _, leaf_path = self._fallback_parent_path(
                root, components, create=False
            )
        except FileNotFoundError:
            return True
        if not leaf_path.exists():
            return True
        if leaf_path.is_symlink() or not leaf_path.is_file():
            raise ValueError("Only regular local media files can be deleted.")
        leaf_path.unlink()
        return True

    def get_url(self, storage_key: str, expires_in: int = None) -> str:
        components = self._storage_parts(storage_key)
        # Reject existing symlinked parents/final entries before publishing a URL.
        if self._supports_secure_dir_fd():
            try:
                parent_fd, leaf_name = self._open_parent_directory(
                    components, create=False
                )
            except FileNotFoundError:
                parent_fd = None
            if parent_fd is not None:
                try:
                    try:
                        entry = os.stat(
                            leaf_name, dir_fd=parent_fd, follow_symlinks=False
                        )
                    except FileNotFoundError:
                        pass
                    else:
                        if stat.S_ISLNK(entry.st_mode):
                            raise ValueError("Local media files cannot be symlinks.")
                        if not stat.S_ISREG(entry.st_mode):
                            raise ValueError("Local media objects must be regular files.")
                finally:
                    os.close(parent_fd)
        else:
            try:
                _, leaf_path = self._fallback_parent_path(
                    self._get_base_path(), components, create=False
                )
            except FileNotFoundError:
                leaf_path = None
            if leaf_path is not None:
                if leaf_path.is_symlink():
                    raise ValueError("Local media files cannot be symlinks.")
                if leaf_path.exists() and not leaf_path.is_file():
                    raise ValueError("Local media objects must be regular files.")

        from flask import current_app

        prefix = current_app.config.get("MEDIA_LOCAL_URL_PREFIX", "/media/files")
        return f"{prefix}/{'/'.join(components)}"

    def exists(self, storage_key: str) -> bool:
        components = self._storage_parts(storage_key)
        if self._supports_secure_dir_fd():
            try:
                parent_fd, leaf_name = self._open_parent_directory(
                    components, create=False
                )
            except FileNotFoundError:
                return False
            try:
                try:
                    entry = os.stat(
                        leaf_name, dir_fd=parent_fd, follow_symlinks=False
                    )
                except FileNotFoundError:
                    return False
                if stat.S_ISLNK(entry.st_mode):
                    raise ValueError("Local media files cannot be symlinks.")
                return stat.S_ISREG(entry.st_mode)
            finally:
                os.close(parent_fd)

        try:
            _, leaf_path = self._fallback_parent_path(
                self._get_base_path(), components, create=False
            )
        except FileNotFoundError:
            return False
        if leaf_path.is_symlink():
            raise ValueError("Local media files cannot be symlinks.")
        return leaf_path.is_file()

    def get_raw(self, storage_key: str):
        components = self._storage_parts(storage_key)
        file_descriptor = self._open_leaf(
            components,
            os.O_RDONLY,
            create_parents=False,
        )
        return os.fdopen(file_descriptor, "rb")
