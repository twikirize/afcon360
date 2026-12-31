"""Strict, bounded decoders for camera-captured KYC image data URLs."""

from __future__ import annotations

import base64
import binascii
from io import BytesIO

from werkzeug.datastructures import FileStorage

from app.media.validators import sniff_type


_DATA_URL_TYPES = {
    "data:image/jpeg;base64": ("image/jpeg", "selfie-captured.jpg"),
    "data:image/png;base64": ("image/png", "selfie-captured.png"),
}


def decode_selfie_data_url(data_url: str, *, max_encoded_bytes: int) -> FileStorage:
    """Decode a camera selfie without trusting MIME text or allocating unbounded data."""
    if not isinstance(data_url, str) or not data_url:
        raise ValueError("A selfie image is required.")
    try:
        encoded_size = len(data_url.encode("ascii"))
    except UnicodeEncodeError as exc:
        raise ValueError("The selfie data URL is invalid.") from exc

    if max_encoded_bytes <= 0 or encoded_size > max_encoded_bytes:
        raise ValueError("The captured selfie is too large.")

    header, separator, encoded = data_url.partition(",")
    declared_type, filename = _DATA_URL_TYPES.get(header.lower(), (None, None))
    if not separator or not declared_type or not encoded:
        raise ValueError("Only base64 JPEG or PNG selfies are supported.")
    if len(encoded) % 4 != 0:
        raise ValueError("The selfie data URL has invalid base64 encoding.")

    # Check the maximum decoded size before base64 allocates the output buffer.
    maximum_decoded_bytes = (max_encoded_bytes // 4) * 3
    if len(encoded) // 4 * 3 > maximum_decoded_bytes:
        raise ValueError("The captured selfie is too large.")

    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("The selfie data URL has invalid base64 encoding.") from exc

    if not raw or len(raw) > maximum_decoded_bytes:
        raise ValueError("The captured selfie is empty or too large.")

    actual_type = sniff_type(raw[:32])
    if actual_type != declared_type:
        raise ValueError("The selfie bytes do not match the declared image type.")

    return FileStorage(
        stream=BytesIO(raw),
        filename=filename,
        content_type=declared_type,
    )
