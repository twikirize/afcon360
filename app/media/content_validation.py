"""Shared validation of media payload bytes before canonical storage/promotion."""

from __future__ import annotations

import warnings
from typing import Any

from app.media import validators


def inspect_media_payload(
    file_obj: Any,
    module_config: dict,
    *,
    expected_mime_type: str | None = None,
    max_bytes: int,
) -> dict:
    """Verify bytes and parse supported media formats without storing the file.

    Call only after the caller has applied its malware scan. Used by ordinary
    multipart/chunk uploads and the direct-to-storage confirmation boundary.
    """
    if max_bytes <= 0:
        raise ValueError("The media byte limit is not configured.")

    try:
        file_obj.seek(0)
        header = file_obj.read(32)
        actual_mime_type = validators.sniff_type(header)
        if not actual_mime_type:
            raise ValueError("The uploaded file content type could not be verified.")

        allowed_types = module_config.get("allowed_types", [])
        if actual_mime_type not in allowed_types:
            raise ValueError("This file type is not allowed for this media module.")

        if expected_mime_type:
            expected = expected_mime_type.split(";", 1)[0].strip().lower()
            if actual_mime_type != expected:
                raise ValueError("The uploaded file content does not match its declared type.")

        width = height = None
        is_animated = False

        if actual_mime_type == "application/pdf":
            from flask import current_app
            from app.media.processors.document import DocumentProcessor

            DocumentProcessor.validate_pdf(
                file_obj,
                max_pages=int(current_app.config.get("MEDIA_MAX_PDF_PAGES", 100)),
                max_bytes=max_bytes,
            )
        elif actual_mime_type.startswith("image/"):
            # Importing ImageProcessor registers the HEIC/HEIF decoder in this
            # process before PIL attempts to inspect the upload.
            from PIL import Image as PILImage
            from app.media.processors.image import ImageProcessor
            from app.media.utils.content_moderator import ContentModerator

            file_obj.seek(0)
            with warnings.catch_warnings():
                warnings.simplefilter("error", PILImage.DecompressionBombWarning)
                with PILImage.open(file_obj) as image:
                    width, height = image.size
                    image.verify()

            file_obj.seek(0)
            safe, reason = ContentModerator.moderate(
                file_obj,
                width=width,
                height=height,
            )
            if not safe:
                raise ValueError(f"File rejected: {reason}")

            file_obj.seek(0)
            is_animated = ImageProcessor.is_animated(file_obj)

        return {
            "mime_type": actual_mime_type,
            "media_type": "document" if actual_mime_type == "application/pdf" else "photo",
            "width": width,
            "height": height,
            "is_animated": bool(is_animated),
        }
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("The uploaded media is invalid or cannot be safely inspected.") from exc
    finally:
        try:
            file_obj.seek(0)
        except Exception:
            pass
