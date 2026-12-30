# app/media/storage/local.py

import errno
import os
import re
import shutil
import stat
from pathlib import Path

from werkzeug.utils import safe_join, secure_filename

from app.media.storage import StorageBackend


class LocalStorageBackend(StorageBackend):
    """
    Filesystem storage for local development.

    Treat every stored key as untrusted. On POSIX, use directory descriptors
    and O_NOFOLLOW for each component so no user-controlled absolute path is
    ever passed to open/stat/unlink. A guarded portable fallback is retained
    for development platforms without dir_fd support.
    """

    _MAX_KEY_LENGTH = 500
    _MAX_COMPONENTS = 32
    _MAX_COMPONENT_BYTES = 255
    _RESERVED_WINDOWS_NAMES = frozenset({"CON", "PRN", "AUX", "NUL"})
    _SAFE_COMPONENT_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,254}"

    def __init__(self, base_path: str | None = None, url_prefix: str | None = None):
        self.base_path = base_path
        self.url_prefix = url_prefix

    def _get_base_path(self) -> str:
        from flask import current_app

        configured_path = self.base_path or current_app.config.get(
            "MEDIA_LOCAL_PATH", "/tmp/afcon360_media"
        )
        media_root = Path(os.path.expanduser(os.fspath(configured_path)))
        media_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        base_path = str(media_root.resolve(strict=True))
        if base_path == os.path.abspath(os.sep):
            raise ValueError("The local media root cannot be a filesystem root.")

        # This directory may contain KYC documents and must not be traversable
        # by other local users.
        try:
            os.chmod(base_path, 0o700)
        except OSError:
            # Deployment-managed read-only roots remain permission-managed by
            # their operator; no untrusted key is used to resolve this root.
            pass
        return base_path

    @classmethod
    def _safe_component(cls, component: str) -> str:
        """Return one filesystem path segment validated with Werkzeug."""
        if not isinstance(component, str) or not component:
            raise ValueError("Invalid local media path component.")

        # safe_join is the path-containment boundary recognized by Werkzeug
        # and static analysis. Reduce its checked single-segment result to the
        # component passed to descriptor-relative filesystem operations.
        safe_path = safe_join(".", component)
        if safe_path is None:
            raise ValueError("Local media path component is not contained.")

        safe_component = os.path.basename(safe_path)
        if (
            not safe_component
            or safe_component != component
            or secure_filename(safe_component) != safe_component
            or re.fullmatch(
                cls._SAFE_COMPONENT_PATTERN, safe_component, flags=re.ASCII
            ) is None
        ):
            raise ValueError("Local media path component is not safe.")
        return safe_component

    def _validated_components(self, storage_key: str) -> tuple[str, ...]:
        """Validate each logical key component using Werkzeug path joining."""
        if (
            not isinstance(storage_key, str)
            or not storage_key
            or len(storage_key) > self._MAX_KEY_LENGTH
            or not storage_key.strip()
            or "\x00" in storage_key
            or "\\" in storage_key
            or storage_key.startswith("/")
        ):
            raise ValueError("Invalid local media storage key.")

        raw_components = storage_key.split("/")
        if (
            len(raw_components) > self._MAX_COMPONENTS
            or any(not part or part in {".", ".."} for part in raw_components)
        ):
            raise ValueError("Local media storage key contains an unsafe path component.")

        safe_components = []
        for component in raw_components:
            safe_component = self._safe_component(component)
            if (
                len(os.fsencode(safe_component)) > self._MAX_COMPONENT_BYTES
                or safe_component.endswith(".")
            ):
                raise ValueError("Local media storage key contains an unsafe path component.")

            device_name = safe_component.split(".", 1)[0].upper()
            if (
                device_name in self._RESERVED_WINDOWS_NAMES
                or (
                    len(device_name) == 4
                    and device_name[:3] in {"COM", "LPT"}
                    and device_name[3] in "123456789"
                )
            ):
                raise ValueError("Local media storage key uses a reserved device name.")

            safe_components.append(safe_component)

        return tuple(safe_components)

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
        Open each parent relative to its already-open parent descriptor.

        O_NOFOLLOW applies to every segment, closing the parent-symlink race
        that a realpath-then-open string check cannot close.
        """
        directory_fd = os.open(
            self._get_base_path(), self._directory_flags()
        )
        try:
            for component in components[:-1]:
                safe_component = self._safe_component(component)

                try:
                    child_fd = os.open(
                        safe_component,
                        self._directory_flags(),
                        dir_fd=directory_fd,
                    )
                except FileNotFoundError:
                    if not create:
                        raise
                    try:
                        os.mkdir(
                            safe_component,
                            mode=0o700,
                            dir_fd=directory_fd,
                        )
                    except FileExistsError:
                        # Re-open with O_NOFOLLOW; a concurrently-created
                        # symlink or file is rejected by the next call.
                        pass
                    child_fd = os.open(
                        safe_component,
                        self._directory_flags(),
                        dir_fd=directory_fd,
                    )
                except OSError as exc:
                    if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                        raise ValueError(
                            "Local media directories cannot contain symlinks or files."
                        ) from exc
                    raise

                os.close(directory_fd)
                directory_fd = child_fd

            safe_leaf = self._safe_component(components[-1])
            return directory_fd, safe_leaf
        except Exception:
            os.close(directory_fd)
            raise

    @staticmethod
    def _is_link_or_junction(path: str) -> bool:
        candidate = Path(path)
        is_junction = getattr(candidate, "is_junction", None)
        return os.path.islink(path) or bool(is_junction and is_junction())

    def _fallback_path(
        self, components: tuple[str, ...], *, create_parents: bool
    ) -> str:
        """
        Portable fallback for systems without POSIX directory descriptors.

        Resolve and prove containment before every filesystem operation. The
        final returned path is the normalized path that passed the boundary
        check, not a path reconstructed later from the original key.
        """
        base_path = self._get_base_path()
        root_prefix = base_path.rstrip(os.sep) + os.sep
        current = base_path

        for component in components[:-1]:
            safe_component = self._safe_component(component)
            candidate = safe_join(current, safe_component)
            if candidate is None:
                raise ValueError("Local media path escapes the media root.")
            resolved_candidate = os.path.normpath(os.path.realpath(candidate))
            try:
                candidate_is_contained = (
                    os.path.commonpath((base_path, resolved_candidate)) == base_path
                )
            except ValueError:
                candidate_is_contained = False
            if (
                not candidate_is_contained
                or not resolved_candidate.startswith(root_prefix)
            ):
                raise ValueError("Local media storage key resolves outside the media root.")

            # Do not inspect or create the candidate until its canonical path
            # is proven below the trusted media root.
            if self._is_link_or_junction(candidate):
                raise ValueError("Local media directories cannot be symlinks or junctions.")
            if create_parents:
                try:
                    os.mkdir(candidate, mode=0o700)
                except FileExistsError:
                    pass
            elif not os.path.isdir(candidate):
                raise FileNotFoundError(candidate)

            if self._is_link_or_junction(candidate):
                raise ValueError("Local media directories cannot be symlinks or junctions.")
            if not os.path.isdir(candidate):
                raise ValueError("Local media parent path is not a directory.")

            current = os.path.normpath(os.path.realpath(candidate))
            try:
                current_is_contained = (
                    os.path.commonpath((base_path, current)) == base_path
                )
            except ValueError:
                current_is_contained = False
            if not current_is_contained or not current.startswith(root_prefix):
                raise ValueError("Local media storage key resolves outside the media root.")

        safe_leaf = self._safe_component(components[-1])
        full_path = safe_join(current, safe_leaf)
        if full_path is None:
            raise ValueError("Local media path escapes the media root.")
        resolved_path = os.path.normpath(os.path.realpath(full_path))
        try:
            path_is_contained = (
                os.path.commonpath((base_path, resolved_path)) == base_path
            )
        except ValueError:
            path_is_contained = False
        if not path_is_contained or not resolved_path.startswith(root_prefix):
            raise ValueError("Local media storage key resolves outside the media root.")

        if self._is_link_or_junction(full_path):
            raise ValueError("Local media files cannot be symlinks or junctions.")
        return resolved_path

    @staticmethod
    def _require_fallback_path_within_root(base_path: str, full_path: str) -> str:
        """
        Re-prove containment immediately before a portable-fallback file sink.
        """
        root_path = os.path.normpath(os.path.realpath(base_path))
        canonical_path = os.path.normpath(os.path.realpath(full_path))
        root_prefix = root_path.rstrip(os.sep) + os.sep
        try:
            contained = os.path.commonpath((root_path, canonical_path)) == root_path
        except ValueError:
            contained = False
        if not contained or not canonical_path.startswith(root_prefix):
            raise ValueError("Local media storage key resolves outside the media root.")
        return canonical_path

    @staticmethod
    def _require_regular_file(file_descriptor: int) -> None:
        try:
            if not stat.S_ISREG(os.fstat(file_descriptor).st_mode):
                raise ValueError("Local media objects must be regular files.")
        except Exception:
            os.close(file_descriptor)
            raise

    def save(self, file_obj, storage_key: str, content_type: str) -> str:
        components = self._validated_components(storage_key)
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)

        if self._supports_secure_dir_fd():
            parent_fd, safe_leaf = self._open_parent_directory(
                components, create=True
            )
            try:
                if re.fullmatch(
                    self._SAFE_COMPONENT_PATTERN, safe_leaf, flags=re.ASCII
                ) is None:
                    raise ValueError("Local media filename is not safe.")
                try:
                    file_descriptor = os.open(
                        safe_leaf,
                        flags,
                        0o600,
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
            base_path = self._get_base_path()
            full_path = self._fallback_path(
                components, create_parents=True
            )
            full_path = self._require_fallback_path_within_root(base_path, full_path)
            file_descriptor = os.open(full_path, flags, 0o600)

        self._require_regular_file(file_descriptor)
        with os.fdopen(file_descriptor, "wb") as destination:
            shutil.copyfileobj(file_obj, destination)

        from flask import current_app

        prefix = self.url_prefix or current_app.config.get("MEDIA_LOCAL_URL_PREFIX", "/media/files")
        return f"{prefix}/{'/'.join(components)}"

    def delete(self, storage_key: str, version_id: str | None = None) -> bool:
        if version_id:
            raise ValueError("Local filesystem storage does not support object versions.")
        components = self._validated_components(storage_key)
        if self._supports_secure_dir_fd():
            try:
                parent_fd, safe_leaf = self._open_parent_directory(
                    components, create=False
                )
            except FileNotFoundError:
                return True

            try:
                if re.fullmatch(
                    self._SAFE_COMPONENT_PATTERN, safe_leaf, flags=re.ASCII
                ) is None:
                    raise ValueError("Local media filename is not safe.")
                try:
                    entry = os.stat(
                        safe_leaf,
                        dir_fd=parent_fd,
                        follow_symlinks=False,
                    )
                except FileNotFoundError:
                    return True

                if stat.S_ISLNK(entry.st_mode):
                    raise ValueError("Local media files cannot be symlinks.")
                if not stat.S_ISREG(entry.st_mode):
                    raise ValueError("Only regular local media files can be deleted.")
                try:
                    os.unlink(safe_leaf, dir_fd=parent_fd)
                except FileNotFoundError:
                    pass
            finally:
                os.close(parent_fd)
            return True

        try:
            base_path = self._get_base_path()
            full_path = self._fallback_path(
                components, create_parents=False
            )
            full_path = self._require_fallback_path_within_root(base_path, full_path)
        except FileNotFoundError:
            return True
        if not os.path.isfile(full_path):
            raise ValueError("Only regular local media files can be deleted.")
        try:
            os.remove(full_path)
        except FileNotFoundError:
            pass
        return True

    def get_url(
        self,
        storage_key: str,
        expires_in: int = None,
        version_id: str | None = None,
    ) -> str:
        if version_id:
            raise ValueError("Local filesystem storage does not support object versions.")
        components = self._validated_components(storage_key)
        from flask import current_app

        prefix = self.url_prefix or current_app.config.get("MEDIA_LOCAL_URL_PREFIX", "/media/files")
        return f"{prefix}/{'/'.join(components)}"

    def exists(self, storage_key: str, version_id: str | None = None) -> bool:
        if version_id:
            raise ValueError("Local filesystem storage does not support object versions.")
        components = self._validated_components(storage_key)
        if self._supports_secure_dir_fd():
            try:
                parent_fd, safe_leaf = self._open_parent_directory(
                    components, create=False
                )
            except FileNotFoundError:
                return False
            try:
                if re.fullmatch(
                    self._SAFE_COMPONENT_PATTERN, safe_leaf, flags=re.ASCII
                ) is None:
                    raise ValueError("Local media filename is not safe.")
                try:
                    entry = os.stat(
                        safe_leaf,
                        dir_fd=parent_fd,
                        follow_symlinks=False,
                    )
                except FileNotFoundError:
                    return False
                if stat.S_ISLNK(entry.st_mode):
                    raise ValueError("Local media files cannot be symlinks.")
                return stat.S_ISREG(entry.st_mode)
            finally:
                os.close(parent_fd)

        try:
            base_path = self._get_base_path()
            full_path = self._fallback_path(
                components, create_parents=False
            )
            full_path = self._require_fallback_path_within_root(base_path, full_path)
        except FileNotFoundError:
            return False
        if os.path.islink(full_path):
            raise ValueError("Local media files cannot be symlinks.")
        return os.path.isfile(full_path)

    def get_metadata(
        self, storage_key: str, version_id: str | None = None
    ) -> dict:
        """Return size metadata for a local object; local files have no version ID."""
        if version_id:
            raise ValueError("Local filesystem storage does not support object versions.")
        stored_file = self.get_raw(storage_key)
        try:
            stored_file.seek(0, os.SEEK_END)
            content_length = stored_file.tell()
        finally:
            stored_file.close()
        return {
            "ContentLength": content_length,
            "ContentType": None,
            "VersionId": None,
        }

    def get_raw(self, storage_key: str, version_id: str | None = None):
        if version_id:
            raise ValueError("Local filesystem storage does not support object versions.")
        components = self._validated_components(storage_key)
        flags = os.O_RDONLY
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)

        if self._supports_secure_dir_fd():
            parent_fd, safe_leaf = self._open_parent_directory(
                components, create=False
            )
            try:
                if re.fullmatch(
                    self._SAFE_COMPONENT_PATTERN, safe_leaf, flags=re.ASCII
                ) is None:
                    raise ValueError("Local media filename is not safe.")
                try:
                    file_descriptor = os.open(
                        safe_leaf,
                        flags,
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
            base_path = self._get_base_path()
            full_path = self._fallback_path(
                components, create_parents=False
            )
            full_path = self._require_fallback_path_within_root(base_path, full_path)
            file_descriptor = os.open(full_path, flags)

        self._require_regular_file(file_descriptor)
        return os.fdopen(file_descriptor, "rb")
