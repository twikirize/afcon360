# app/media/storage/local.py

import errno
import os
import re
import shutil
import stat

from app.media.storage import StorageBackend


class LocalStorageBackend(StorageBackend):
    """
    Filesystem storage for local development.

    Storage keys are untrusted database values. Resolve each key beneath the
    configured media root, validate the canonical path against an allow-list,
    then use directory descriptors and O_NOFOLLOW on POSIX to prevent symlink
    races while opening the resolved object.
    """

    _KEY_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,254}$")
    _CANONICAL_PATH = re.compile(r"^[\w\s./\\:-]+$")

    def _get_base_path(self) -> str:
        from flask import current_app

        configured_path = current_app.config.get(
            "MEDIA_LOCAL_PATH", "/tmp/afcon360_media"
        )
        base_path = os.path.expanduser(os.fspath(configured_path))
        os.makedirs(base_path, mode=0o700, exist_ok=True)
        resolved = os.path.normpath(os.path.realpath(base_path))
        if os.path.dirname(resolved) == resolved:
            raise ValueError("The local media root cannot be a filesystem root.")
        if not self._CANONICAL_PATH.fullmatch(resolved):
            raise ValueError("The configured local media root contains unsafe characters.")
        return resolved

    @classmethod
    def _storage_parts(cls, storage_key: str) -> tuple[str, ...]:
        """
        Canonicalize a stored key and return only safe components relative to
        MEDIA_LOCAL_PATH. CodeQL's path check is deliberately applied to the
        normalized real path before it is used in any filesystem operation.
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
        if (
            len(supplied_parts) > 32
            or any(not part or part in {".", ".."} for part in supplied_parts)
            or any(not cls._KEY_COMPONENT.fullmatch(part) for part in supplied_parts)
        ):
            raise ValueError("Local media storage key contains an unsafe path component.")

        reserved_names = {"CON", "PRN", "AUX", "NUL"}
        for component in supplied_parts:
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

        base_path = cls._active_base_path()
        try:
            canonical_path = os.path.normpath(
                os.path.realpath(os.path.join(base_path, storage_key))
            )
            common_path = os.path.commonpath((base_path, canonical_path))
        except (OSError, ValueError) as exc:
            raise ValueError("Local media storage key could not be safely resolved.") from exc

        # This allow-list check is applied to the complete real path, not the
        # raw user/DB value. It rejects control chars and path metacharacters
        # before the canonical path is used by the filesystem APIs.
        if not cls._CANONICAL_PATH.fullmatch(canonical_path):
            raise ValueError("Resolved local media path contains unsafe characters.")

        root_prefix = base_path.rstrip(os.sep) + os.sep
        if common_path != base_path or not canonical_path.startswith(root_prefix):
            raise ValueError("Local media storage key resolves outside the media root.")

        relative_path = os.path.relpath(canonical_path, base_path)
        if (
            relative_path in {"", ".", ".."}
            or relative_path.startswith(".." + os.sep)
            or os.path.isabs(relative_path)
        ):
            raise ValueError("Local media storage key is not a contained relative path.")

        resolved_parts = tuple(relative_path.split(os.sep))
        if (
            len(resolved_parts) > 32
            or any(not cls._KEY_COMPONENT.fullmatch(part) for part in resolved_parts)
        ):
            raise ValueError("Resolved local media path contains an unsafe component.")

        return resolved_parts

    @staticmethod
    def _active_base_path() -> str:
        # Separate helper keeps the configured root source distinct from the
        # storage key while sharing the same canonicalization checks.
        from flask import current_app

        configured_path = current_app.config.get(
            "MEDIA_LOCAL_PATH", "/tmp/afcon360_media"
        )
        base_path = os.path.expanduser(os.fspath(configured_path))
        os.makedirs(base_path, mode=0o700, exist_ok=True)
        resolved = os.path.normpath(os.path.realpath(base_path))
        if os.path.dirname(resolved) == resolved:
            raise ValueError("The local media root cannot be a filesystem root.")
        if not LocalStorageBackend._CANONICAL_PATH.fullmatch(resolved):
            raise ValueError("The configured local media root contains unsafe characters.")
        return resolved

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
        directory_fd = os.open(self._get_base_path(), self._directory_flags())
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
                        # Re-open with O_NOFOLLOW; concurrent symlink or
                        # non-directory creation is rejected there.
                        pass
                    child_fd = os.open(
                        component,
                        self._directory_flags(),
                        dir_fd=directory_fd,
                    )
                except OSError as exc:
                    if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                        raise ValueError(
                            "Local media paths cannot contain symlinks or files."
                        ) from exc
                    raise

                os.close(directory_fd)
                directory_fd = child_fd

            return directory_fd, components[-1]
        except Exception:
            os.close(directory_fd)
            raise

    def _fallback_parent_path(
        self, components: tuple[str, ...], *, create: bool
    ) -> tuple[str, str]:
        """
        Portable fallback for platforms without POSIX dir_fd operations.
        Every component comes from _storage_parts' canonical-path allow-list.
        """
        root = self._get_base_path()
        current = root
        for component in components[:-1]:
            candidate = os.path.normpath(
                os.path.realpath(os.path.join(current, component))
            )
            if not self._CANONICAL_PATH.fullmatch(candidate):
                raise ValueError("Resolved local media path contains unsafe characters.")
            if not self._is_contained(root, candidate):
                raise ValueError("Local media storage key resolves outside the media root.")
            if create:
                os.makedirs(candidate, mode=0o700, exist_ok=True)
            elif not os.path.isdir(candidate):
                raise FileNotFoundError(candidate)
            if os.path.islink(candidate) or not os.path.isdir(candidate):
                raise ValueError("Local media parent path is not a safe directory.")
            current = candidate

        leaf_path = os.path.normpath(
            os.path.realpath(os.path.join(current, components[-1]))
        )
        if not self._CANONICAL_PATH.fullmatch(leaf_path):
            raise ValueError("Resolved local media path contains unsafe characters.")
        if not self._is_contained(root, leaf_path):
            raise ValueError("Local media storage key resolves outside the media root.")
        return current, leaf_path

    @staticmethod
    def _is_contained(root: str, candidate: str) -> bool:
        try:
            return os.path.commonpath((root, candidate)) == root
        except ValueError:
            return False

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
            _, leaf_path = self._fallback_parent_path(
                components, create=create_parents
            )
            if os.path.islink(leaf_path):
                raise ValueError("Local media files cannot be symlinks.")
            file_descriptor = os.open(
                leaf_path,
                flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0),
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

        try:
            _, leaf_path = self._fallback_parent_path(
                components, create=False
            )
        except FileNotFoundError:
            return True
        if os.path.islink(leaf_path) or not os.path.isfile(leaf_path):
            raise ValueError("Only regular local media files can be deleted.")
        try:
            os.remove(leaf_path)
        except FileNotFoundError:
            pass
        return True

    def get_url(self, storage_key: str, expires_in: int = None) -> str:
        components = self._storage_parts(storage_key)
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
                        if stat.S_ISLNK(entry.st_mode) or not stat.S_ISREG(entry.st_mode):
                            raise ValueError("Local media URL must reference a regular file.")
                finally:
                    os.close(parent_fd)
        else:
            try:
                _, leaf_path = self._fallback_parent_path(
                    components, create=False
                )
            except FileNotFoundError:
                leaf_path = None
            if leaf_path is not None and (
                os.path.islink(leaf_path)
                or (os.path.exists(leaf_path) and not os.path.isfile(leaf_path))
            ):
                raise ValueError("Local media URL must reference a regular file.")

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
                components, create=False
            )
        except FileNotFoundError:
            return False
        if os.path.islink(leaf_path):
            raise ValueError("Local media files cannot be symlinks.")
        return os.path.isfile(leaf_path)

    def get_raw(self, storage_key: str):
        components = self._storage_parts(storage_key)
        file_descriptor = self._open_leaf(
            components,
            os.O_RDONLY,
            create_parents=False,
        )
        return os.fdopen(file_descriptor, "rb")
