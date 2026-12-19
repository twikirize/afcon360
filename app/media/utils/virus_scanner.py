# app/media/utils/virus_scanner.py
"""
Virus/malware scanning for uploaded files.
Uses ClamAV when available. FAIL-CLOSED: if ClamAV is unavailable, reject upload.
"""

import os
import subprocess
import tempfile
import logging
from typing import Tuple

logger = logging.getLogger(__name__)


class VirusScanner:
    """
    Scan files for malware/viruses.
    Primary: ClamAV (clamdscan daemon)
    FAIL-CLOSED: If ClamAV daemon is not responding, the scan FAILS (rejects upload).
    No silent fallback to weak signature checks.
    """

    # Known malicious patterns (basic signature check) - ONLY used for logging/alerting
    # EICAR standard test file (68 bytes)
    MALICIOUS_SIGNATURES = [
        b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*",
        b'<script',
        b'<?php',
        b'<%eval',
        b'<%execute',
    ]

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
            # Sanitize extension: only allow alphanumeric + dot, max 10 chars
            ext = os.path.splitext(filename)[1]
            safe_ext = "".join(c for c in ext if c.isalnum() or c == ".")[:10]

            with tempfile.NamedTemporaryFile(delete=False, suffix=safe_ext) as tmp:
                tmp_path = tmp.name
                file_obj.seek(0)
                tmp.write(file_obj.read())

            file_obj.seek(0)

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
                except OSError:
                    pass