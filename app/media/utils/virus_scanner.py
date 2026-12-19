# app/media/utils/virus_scanner.py
"""
Virus/malware scanning for uploaded files.
Uses ClamAV when available, falls back to magic-byte signature checks.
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
    Fallback: Signature-based magic byte checks
    """

    # Known malicious patterns (basic signature check)
    # EICAR standard test file (68 bytes)
    # Note: In Python source, \P is not a valid escape so we use the raw bytes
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
            # clamdscan --ping returns 0 if daemon responds, non-zero otherwise
            return result.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False

    @classmethod
    def is_clamav_available(cls) -> bool:
        """
        Check if ClamAV is available (executable exists).
        For actual daemon health, use is_clamav_daemon_responding().
        """
        try:
            result = subprocess.run(
                ['clamdscan', '--version'],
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
        Raises on daemon errors so caller can decide on fallback.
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
                # Parse threat name from output
                output = result.stdout or result.stderr
                if "FOUND" in output:
                    threat = output.split("FOUND")[0].strip().split("/")[-1]
                    return False, threat
                return False, "Unknown threat"
            else:
                # Daemon error (connection refused, etc.) - raise to trigger fallback
                logger.warning(f"ClamAV daemon error (return code {result.returncode}): {result.stderr}")
                raise RuntimeError(f"ClamAV daemon error: {result.stderr}")

        except subprocess.TimeoutExpired:
            logger.error("ClamAV scan timed out")
            raise RuntimeError("ClamAV scan timed out")
        except Exception as e:
            logger.error(f"ClamAV scan failed: {e}")
            raise

    @classmethod
    def scan_with_signatures(cls, file_obj) -> Tuple[bool, str]:
        """
        Fallback: Check file against known malicious signatures.
        Returns (is_clean, threat_name).
        """
        try:
            file_obj.seek(0)
            content = file_obj.read(4096)  # Check first 4KB
            file_obj.seek(0)

            content_lower = content.lower()

            for sig in cls.MALICIOUS_SIGNATURES:
                if sig in content or sig.lower() in content_lower:
                    return False, f"Suspicious pattern detected: {sig[:20]}"

            return True, ""

        except Exception as e:
            logger.error(f"Signature scan failed: {e}")
            raise

    @classmethod
    def scan(cls, file_obj, filename: str = "upload") -> Tuple[bool, str]:
        """
        Main scan entry point.
        Tries ClamAV first, falls back to signature check on ANY ClamAV failure.
        Returns (is_clean, threat_name).
        Never fails open silently.
        """
        # Write to temp file for ClamAV
        # Sanitize extension: only allow alphanumeric + dot, max 10 chars
        ext = os.path.splitext(filename)[1]
        safe_ext = "".join(c for c in ext if c.isalnum() or c == ".")[:10]
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=safe_ext) as tmp:
                file_obj.seek(0)
                tmp.write(file_obj.read())
                tmp_path = tmp.name

            file_obj.seek(0)

            # Try ClamAV first - only if daemon is actually responding
            if cls.is_clamav_daemon_responding():
                try:
                    is_clean, threat = cls.scan_with_clamav(tmp_path)
                    return is_clean, threat
                except RuntimeError as e:
                    # ClamAV daemon failed - fall through to signature fallback
                    logger.warning(f"ClamAV scan failed, falling back to signatures: {e}")
            else:
                logger.info("ClamAV daemon not responding, using signature fallback")

            # Fallback to signature check
            return cls.scan_with_signatures(file_obj)

        finally:
            # Clean up temp file
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass