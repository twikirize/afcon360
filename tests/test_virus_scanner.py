"""Contract tests for VirusScanner - fail-closed ClamAV scanning."""

import pytest
from io import BytesIO
from unittest.mock import patch, MagicMock

from app.media.utils.virus_scanner import VirusScanner


class TestVirusScannerAvailability:
    """Tests for ClamAV availability checks."""

    @patch('subprocess.run')
    def test_is_clamav_daemon_responding_true(self, mock_run):
        """Daemon responding when clamdscan --ping returns 0."""
        mock_run.return_value = MagicMock(returncode=0)
        assert VirusScanner.is_clamav_daemon_responding() is True
        mock_run.assert_called_once_with(
            ['clamdscan', '--ping'],
            capture_output=True,
            timeout=5
        )

    @patch('subprocess.run')
    def test_is_clamav_daemon_responding_false(self, mock_run):
        """Daemon not responding when clamdscan --ping returns non-zero."""
        mock_run.return_value = MagicMock(returncode=1)
        assert VirusScanner.is_clamav_daemon_responding() is False

    @patch('subprocess.run')
    def test_is_clamav_daemon_responding_timeout(self, mock_run):
        """Daemon not responding on timeout."""
        import subprocess
        mock_run.side_effect = subprocess.TimeoutExpired('cmd', 5)
        assert VirusScanner.is_clamav_daemon_responding() is False

    @patch('subprocess.run')
    def test_is_clamav_daemon_responding_not_found(self, mock_run):
        """Daemon not responding when executable not found."""
        mock_run.side_effect = FileNotFoundError()
        assert VirusScanner.is_clamav_daemon_responding() is False


class TestVirusScannerClamAVScan:
    """Tests for ClamAV scanning behavior."""

    @patch('subprocess.run')
    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=True)
    def test_scan_clean_file(self, mock_responding, mock_run, tmp_path):
        """Clean file returns (True, '')."""
        mock_run.return_value = MagicMock(returncode=0, stdout='', stderr='')
        test_file = tmp_path / "test.txt"
        test_file.write_bytes(b"clean content")

        result = VirusScanner.scan_with_clamav(str(test_file))
        assert result == (True, "")

    @patch('subprocess.run')
    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=True)
    def test_scan_infected_file(self, mock_responding, mock_run, tmp_path):
        """Infected file returns (False, threat_name)."""
        mock_run.return_value = MagicMock(
            returncode=1,
            stdout='/tmp/test.txt: Eicar-Test-Signature FOUND',
            stderr=''
        )
        test_file = tmp_path / "test.txt"
        test_file.write_bytes(b"infected")

        result = VirusScanner.scan_with_clamav(str(test_file))
        assert result[0] is False
        assert "Eicar" in result[1]

    @patch('subprocess.run')
    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=True)
    def test_scan_daemon_error_raises(self, mock_responding, mock_run, tmp_path):
        """Daemon error raises RuntimeError."""
        mock_run.return_value = MagicMock(returncode=2, stdout='', stderr='Connection refused')
        test_file = tmp_path / "test.txt"
        test_file.write_bytes(b"test")

        with pytest.raises(RuntimeError, match="ClamAV daemon error"):
            VirusScanner.scan_with_clamav(str(test_file))

    @patch('subprocess.run')
    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=True)
    def test_scan_timeout_raises(self, mock_responding, mock_run, tmp_path):
        """Timeout raises RuntimeError."""
        import subprocess
        mock_run.side_effect = subprocess.TimeoutExpired('clamdscan', 30)
        test_file = tmp_path / "test.txt"
        test_file.write_bytes(b"test")

        with pytest.raises(RuntimeError, match="ClamAV scan timed out"):
            VirusScanner.scan_with_clamav(str(test_file))


class TestVirusScannerFailClosed:
    """Tests for fail-closed behavior."""

    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=False)
    def test_scan_rejects_when_daemon_unavailable(self, mock_responding):
        """Upload rejected when ClamAV daemon not responding."""
        file_obj = BytesIO(b"any content")
        with pytest.raises(RuntimeError, match="ClamAV daemon not available"):
            VirusScanner.scan(file_obj, "test.pdf")

    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=True)
    @patch('app.media.utils.virus_scanner.VirusScanner.scan_with_clamav', side_effect=RuntimeError("daemon error"))
    def test_scan_rejects_on_clamav_error(self, mock_scan, mock_responding):
        """Upload rejected when ClamAV scan raises."""
        file_obj = BytesIO(b"any content")
        with pytest.raises(RuntimeError, match="daemon error"):
            VirusScanner.scan(file_obj, "test.pdf")

    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=True)
    @patch('app.media.utils.virus_scanner.VirusScanner.scan_with_clamav', side_effect=Exception("unexpected"))
    def test_scan_rejects_on_any_exception(self, mock_scan, mock_responding):
        """Upload rejected on ANY exception (fail-closed)."""
        file_obj = BytesIO(b"any content")
        with pytest.raises(Exception, match="unexpected"):
            VirusScanner.scan(file_obj, "test.pdf")


class TestVirusScannerTempFileCleanup:
    """Tests for temporary file cleanup."""

    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=False)
    def test_temp_file_cleaned_on_rejection(self, mock_responding):
        """Temp file cleaned up even when upload rejected."""
        import tempfile
        import os

        # Track temp files created
        created_files = []
        original_named_temp = tempfile.NamedTemporaryFile

        def tracking_temp(*args, **kwargs):
            f = original_named_temp(*args, **kwargs)
            created_files.append(f.name)
            return f

        with patch('tempfile.NamedTemporaryFile', side_effect=tracking_temp):
            file_obj = BytesIO(b"test")
            try:
                VirusScanner.scan(file_obj, "test.pdf")
            except RuntimeError:
                pass

        # All created temp files should be cleaned up
        for fpath in created_files:
            assert not os.path.exists(fpath), f"Temp file not cleaned: {fpath}"

    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=True)
    @patch('app.media.utils.virus_scanner.VirusScanner.scan_with_clamav', return_value=(True, ""))
    def test_temp_file_cleaned_on_success(self, mock_scan, mock_responding):
        """Temp file cleaned up on successful scan."""
        import tempfile
        import os

        created_files = []
        original_named_temp = tempfile.NamedTemporaryFile

        def tracking_temp(*args, **kwargs):
            f = original_named_temp(*args, **kwargs)
            created_files.append(f.name)
            return f

        with patch('tempfile.NamedTemporaryFile', side_effect=tracking_temp):
            file_obj = BytesIO(b"test")
            result = VirusScanner.scan(file_obj, "test.pdf")
            assert result == (True, "")

        for fpath in created_files:
            assert not os.path.exists(fpath), f"Temp file not cleaned: {fpath}"

    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=True)
    @patch('app.media.utils.virus_scanner.VirusScanner.scan_with_clamav', side_effect=RuntimeError("scan failed"))
    def test_temp_file_cleaned_on_scan_error(self, mock_scan, mock_responding):
        """Temp file cleaned up when scan raises error."""
        import tempfile
        import os

        created_files = []
        original_named_temp = tempfile.NamedTemporaryFile

        def tracking_temp(*args, **kwargs):
            f = original_named_temp(*args, **kwargs)
            created_files.append(f.name)
            return f

        with patch('tempfile.NamedTemporaryFile', side_effect=tracking_temp):
            file_obj = BytesIO(b"test")
            try:
                VirusScanner.scan(file_obj, "test.pdf")
            except RuntimeError:
                pass

        for fpath in created_files:
            assert not os.path.exists(fpath), f"Temp file not cleaned: {fpath}"


class TestVirusScannerExtensionSanitization:
    """Tests for filename extension sanitization."""

    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=False)
    def test_extension_sanitized(self, mock_responding):
        """Dangerous extensions sanitized to safe ones."""
        # Should not raise on any extension
        file_obj = BytesIO(b"test")
        try:
            VirusScanner.scan(file_obj, "test.exe")
        except RuntimeError:
            pass  # Expected - daemon unavailable

        try:
            VirusScanner.scan(file_obj, "test.sh")
        except RuntimeError:
            pass

        try:
            VirusScanner.scan(file_obj, "test..pdf")
        except RuntimeError:
            pass

        try:
            VirusScanner.scan(file_obj, "test.php.jpg")
        except RuntimeError:
            pass

    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=False)
    def test_no_extension_handled(self, mock_responding):
        """Files without extension handled."""
        file_obj = BytesIO(b"test")
        try:
            VirusScanner.scan(file_obj, "test")
        except RuntimeError:
            pass



    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=True)
    @patch('app.media.utils.virus_scanner.VirusScanner.scan_with_clamav', return_value=(True, ""))
    def test_temp_file_cleanup_failure_rejects_upload(self, mock_scan, mock_responding):
        """A clean AV result is not accepted when sensitive temp-file cleanup fails."""
        import os
        import tempfile

        original_unlink = os.unlink
        original_named_temp = tempfile.NamedTemporaryFile
        created_paths = []

        def tracking_temp(*args, **kwargs):
            temp_file = original_named_temp(*args, **kwargs)
            created_paths.append(temp_file.name)
            return temp_file

        try:
            with patch('tempfile.NamedTemporaryFile', side_effect=tracking_temp):
                with patch('app.media.utils.virus_scanner.os.unlink', side_effect=PermissionError("cleanup denied")):
                    with pytest.raises(RuntimeError, match="cleanup failed; upload rejected"):
                        VirusScanner.scan(BytesIO(b"clean content"), "clean.pdf")
        finally:
            for path in created_paths:
                try:
                    original_unlink(path)
                except FileNotFoundError:
                    pass

    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=False)
    def test_temp_suffix_is_constant_and_ignores_untrusted_filename(self, mock_responding):
        """A user-controlled filename must not contribute any part of the temp path."""
        import tempfile

        original_named_temp = tempfile.NamedTemporaryFile
        suffixes = []

        def tracking_temp(*args, **kwargs):
            suffixes.append(kwargs.get("suffix"))
            return original_named_temp(*args, **kwargs)

        with patch("tempfile.NamedTemporaryFile", side_effect=tracking_temp):
            with pytest.raises(RuntimeError, match="daemon not available"):
                VirusScanner.scan(
                    BytesIO(b"test"),
                    "../../upload." + chr(0x202E) + "pdf",
                )

        assert suffixes == [".upload"]


    def test_scan_supports_non_seekable_object_storage_stream(self, monkeypatch):
        """S3/OCI response bodies without seek() can still be scanned."""
        import io

        payload = b"private object-storage upload stream"

        class NonSeekableStream:
            def __init__(self, value):
                self._stream = io.BytesIO(value)

            def read(self, size=-1):
                return self._stream.read(size)

        observed = []

        def scan_path(path):
            with open(path, "rb") as scanned_file:
                observed.append(scanned_file.read())
            return True, ""

        monkeypatch.setattr(
            VirusScanner,
            "is_clamav_daemon_responding",
            classmethod(lambda cls: True),
        )
        monkeypatch.setattr(
            VirusScanner,
            "scan_with_clamav",
            classmethod(lambda cls, path: scan_path(path)),
        )

        result = VirusScanner.scan(NonSeekableStream(payload), "private-evidence.pdf")

        assert result == (True, "")
        assert observed == [payload]


class TestVirusScannerEICAR:
    """Tests for EICAR test file detection (via ClamAV, not signatures)."""

    @patch('app.media.utils.virus_scanner.VirusScanner.is_clamav_daemon_responding', return_value=True)
    @patch('subprocess.run')
    def test_eicar_detected_by_clamav(self, mock_run, mock_responding, tmp_path):
        """EICAR test file detected by ClamAV (not local signatures)."""
        mock_run.return_value = MagicMock(
            returncode=1,
            stdout='/tmp/test.txt: Eicar-Test-Signature FOUND',
            stderr=''
        )
        test_file = tmp_path / "eicar.txt"
        # Write actual EICAR test string
        test_file.write_bytes(
            b'X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*'
        )

        result = VirusScanner.scan_with_clamav(str(test_file))
        # Current parsing extracts "test.txt: Eicar-Test-Signature" from path
        assert result[0] is False
        assert "Eicar" in result[1]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])