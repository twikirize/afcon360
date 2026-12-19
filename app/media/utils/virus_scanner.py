# app/media/utils/virus_scanner.py
"""
Virus/malware scanning for uploaded files.
Uses ClamAV when available. FAIL-CLOSED: if ClamAV is unavailable, reject upload.
"""

import os
import subprocess
import tempfile
import logging
import shutil
from typing import Tuple

logger = logging.getLogger(__name__)


class VirusScanner:
    """
    Scan files for malware/viruses.
    Primary: ClamAV (clamdscan daemon)
    FAIL-CLOSED: If ClamAV daemon is not responding, the scan FAILS (rejects upload).
    No silent fallback to weak signature checks.
    """

    @classmethod
    def is_clamav_daemon_responding(cls) -> bool:
        """
        Check if ClamAV daemon is actually responding (not just executable present).
        Uses clamdscan --ping which tests daemon connectivity.
        """
        try:
            result = subprocess.run(
                ['clamdscan', '--ping'],
                capture_output=True,
                timeout=5
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False

    @classmethod
    def scan_with_clamav(cls, file_path: str) -> Tuple[bool, str]:
        """
        Scan file using ClamAV daemon.
        Returns (is_clean, threat_name).
        Raises on ANY error - caller must handle.
        """
        try:
            result = subprocess.run(
                ['clamdscan', '--no-summary', file_path],
                capture_output=True,
                text=True,
                timeout=30
            )

            # ClamAV returns 0 for clean, 1 for infected
            if result.returncode == 0:
                return True, ""
            elif result.returncode == 1:
                output = result.stdout or result.stderr
                if "FOUND" in output:
                    threat = output.split("FOUND")[0].strip().split("/")[-1]
                    return False, threat
                return False, "Unknown threat"
            else:
                logger.warning(f"ClamAV daemon error (return code {result.returncode}): {result.stderr}")
                raise RuntimeError(f"ClamAV daemon error: {result.stderr}")

        except subprocess.TimeoutExpired:
            logger.error("ClamAV scan timed out")
            raise RuntimeError("ClamAV scan timed out")
        except Exception as e:
            logger.error(f"ClamAV scan failed: {e}")
            raise

    @classmethod
    def scan(cls, file_obj, filename: str = "upload") -> Tuple[bool, str]:
        """
        Main scan entry point.
        FAIL-CLOSED: Only ClamAV scan is accepted. If ClamAV unavailable or fails, REJECT.
        Returns (is_clean, threat_name) on success, raises on failure.
        """
        tmp_path = None
        try:
            # Keep user-controlled filename data out of the temp path. The
            # extension is optional metadata for the scanner, not authority.
            ext = os.path.splitext(filename or "")[1]
            allowed_extension_chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789."
            safe_ext = "".join(c for c in ext if c in allowed_extension_chars)[:10]

            # FileStorage and BytesIO are seekable, but object-storage
            # response bodies (for example S3 StreamingBody) are not. Rewind
            # when supported; otherwise stream from the current position.
            try:
                file_obj.seek(0)
            except (AttributeError, OSError, ValueError):
                pass

            with tempfile.NamedTemporaryFile(delete=False, suffix=safe_ext) as tmp:
                tmp_path = tmp.name
                shutil.copyfileobj(file_obj, tmp, length=1024 * 1024)

            try:
                file_obj.seek(0)
            except (AttributeError, OSError, ValueError):
                pass

            # FAIL-CLOSED: ClamAV daemon MUST be responding
            if not cls.is_clamav_daemon_responding():
                raise RuntimeError("ClamAV daemon not available - upload rejected (fail-closed)")

            is_clean, threat = cls.scan_with_clamav(tmp_path)
            return is_clean, threat

        except Exception as e:
            # Log and re-raise - FAIL CLOSED
            logger.error(f"Virus scan failed (fail-closed): {e}")
            raise
        finally:
            # Guaranteed cleanup - tmp_path assigned before try block
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except FileNotFoundError:
                    pass
                except OSError as cleanup_error:
                    logger.exception("Failed to remove temporary ClamAV scan file")
                    raise RuntimeError(
                        "Temporary virus-scan file cleanup failed; upload rejected."
                    ) from cleanup_error