# app/media/validators.py
"""Content-signature validation for user-supplied media uploads."""

from __future__ import annotations


def sniff_type(header: bytes) -> str:
    """Identify only formats whose leading container signature is understood.

    Never infer a file type from the caller-supplied HTTP Content-Type. That
    value is untrusted metadata and cannot make arbitrary bytes an image/PDF.
    """
    if not isinstance(header, (bytes, bytearray, memoryview)):
        return ""
    header = bytes(header)

    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith(b"%PDF-"):
        return "application/pdf"

    # WebP is a RIFF container. RIFF alone also identifies WAV/AVI and is not
    # sufficient evidence that the object is an image.
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp"

    # ISO-BMFF still-image brands follow the 4-byte box size and 'ftyp'.
    if len(header) >= 12 and header[4:8] == b"ftyp":
        brand = header[8:12]
        if brand in {b"heic", b"heix", b"hevc", b"hevx"}:
            return "image/heic"
        if brand in {b"mif1", b"msf1"}:
            return "image/heif"
        if brand in {b"avif", b"avis"}:
            return "image/avif"

    return ""


class UploadValidator:
    """Check actual file size, byte signature and the module MIME allowlist."""

    @classmethod
    def validate(cls, file, module: str, config: dict) -> tuple[bool, str]:
        try:
            file.seek(0, 2)
            size = file.tell()
            file.seek(0)
        except (AttributeError, OSError, ValueError):
            return False, "The uploaded file size could not be verified."

        max_size = config.get("max_size", 20 * 1024 * 1024)
        if not isinstance(size, int) or size <= 0:
            return False, "The uploaded file is empty or its size is invalid."
        if size > max_size:
            return False, f"File too large. Max {max_size // (1024 * 1024)}MB allowed."

        try:
            header = file.read(32)
        except (OSError, ValueError):
            return False, "The uploaded file content could not be inspected."
        finally:
            try:
                file.seek(0)
            except (AttributeError, OSError, ValueError):
                pass

        actual_type = sniff_type(header)
        if not actual_type:
            return False, "The uploaded file content type could not be verified."

        allowed = config.get("allowed_types", [])
        if actual_type not in allowed:
            return False, f"File type '{actual_type}' is not allowed for {module}."

        return True, ""
