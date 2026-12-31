"""Regression tests for strict media signatures and KYC data URL decoding."""

import base64
import io

from werkzeug.datastructures import FileStorage

from app.kyc.upload_utils import decode_selfie_data_url
from app.media.validators import UploadValidator, sniff_type


def _file(payload: bytes, content_type: str, filename: str = "upload.bin"):
    return FileStorage(
        stream=io.BytesIO(payload),
        filename=filename,
        content_type=content_type,
    )


def test_unrecognized_bytes_cannot_fall_back_to_client_mime_type():
    upload = _file(b"<html><script>alert(1)</script></html>", "image/png", "photo.png")
    valid, reason = UploadValidator.validate(
        upload,
        "user",
        {"max_size": 1024, "allowed_types": ["image/png"]},
    )
    assert valid is False
    assert "could not be verified" in reason.lower()


def test_unknown_pdf_bytes_are_rejected_even_when_client_declares_pdf():
    upload = _file(b"not a pdf document", "application/pdf", "proof.pdf")
    valid, _reason = UploadValidator.validate(
        upload,
        "kyc",
        {"max_size": 1024, "allowed_types": ["application/pdf"]},
    )
    assert valid is False


def test_riff_wave_container_is_not_misidentified_as_webp():
    header = b"RIFF" + (16).to_bytes(4, "little") + b"WAVE" + b"fmt "
    assert sniff_type(header) == ""


def test_riff_avi_container_is_not_misidentified_as_webp():
    header = b"RIFF" + (16).to_bytes(4, "little") + b"AVI " + b"LIST"
    assert sniff_type(header) == ""


def test_webp_requires_riff_and_webp_fourcc():
    header = b"RIFF" + (16).to_bytes(4, "little") + b"WEBP" + b"VP8 "
    assert sniff_type(header) == "image/webp"


def test_heic_and_heif_ftyp_brands_are_classified_separately():
    assert sniff_type((24).to_bytes(4, "big") + b"ftypheic" + b"\0" * 12) == "image/heic"
    assert sniff_type((24).to_bytes(4, "big") + b"ftypmif1" + b"\0" * 12) == "image/heif"


def test_avif_is_not_mislabeled_as_heic():
    assert sniff_type((24).to_bytes(4, "big") + b"ftypavif" + b"\0" * 12) == "image/avif"


def test_valid_jpeg_data_url_decodes_with_a_verified_mime_type():
    raw = b"\xff\xd8\xff" + b"small-test-image"
    data_url = "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")
    upload = decode_selfie_data_url(data_url, max_encoded_bytes=1024)
    assert upload.filename == "selfie-captured.jpg"
    assert upload.content_type == "image/jpeg"
    assert upload.read() == raw


def test_valid_png_data_url_decodes_with_a_verified_mime_type():
    raw = b"\x89PNG\r\n\x1a\n" + b"small-test-image"
    data_url = "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
    upload = decode_selfie_data_url(data_url, max_encoded_bytes=1024)
    assert upload.filename == "selfie-captured.png"
    assert upload.content_type == "image/png"
    assert upload.read() == raw


def test_selfie_data_url_rejects_size_before_decode():
    raw = b"\xff\xd8\xff" + (b"A" * 200)
    data_url = "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")
    try:
        decode_selfie_data_url(data_url, max_encoded_bytes=32)
    except ValueError as exc:
        assert "too large" in str(exc).lower()
    else:
        raise AssertionError("oversized data URL must be rejected")


def test_selfie_data_url_rejects_mime_spoofing():
    raw = b"<svg><script>alert(1)</script></svg>"
    data_url = "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
    try:
        decode_selfie_data_url(data_url, max_encoded_bytes=1024)
    except ValueError as exc:
        assert "bytes do not match" in str(exc).lower()
    else:
        raise AssertionError("MIME spoofing must be rejected")


def test_selfie_data_url_rejects_non_base64_and_non_image_content():
    for data_url in (
        "data:image/jpeg;base64,%%%not-base64%%%",
        "data:image/svg+xml;base64," + base64.b64encode(b"<svg/>").decode("ascii"),
        "data:image/jpeg,not-base64",
    ):
        try:
            decode_selfie_data_url(data_url, max_encoded_bytes=1024)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid data URL must be rejected")


def _valid_pdf_bytes(page_count=1):
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_blank_page(width=612, height=792)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_shared_inspector_uses_restored_runtime_sniffer_after_lazy_import(monkeypatch):
    import importlib

    from app.media import validators
    from app.media import content_validation

    # Simulate another test temporarily patching the module before the shared
    # inspector is imported. Reload while patched, then restore the patch.
    with monkeypatch.context() as patcher:
        patcher.setattr(validators, "sniff_type", lambda _header: "image/png")
        importlib.reload(content_validation)

    payload = _valid_pdf_bytes()
    metadata = content_validation.inspect_media_payload(
        io.BytesIO(payload),
        {"allowed_types": ["application/pdf"]},
        expected_mime_type="application/pdf",
        max_bytes=len(payload),
    )
    assert metadata["mime_type"] == "application/pdf"
    assert metadata["media_type"] == "document"

def test_pdf_upload_requires_a_structurally_valid_pdf():
    from app.media.processors.document import DocumentProcessor

    valid = io.BytesIO(_valid_pdf_bytes())
    assert DocumentProcessor.validate_pdf(valid) == 1
    assert valid.tell() == 0

    invalid = io.BytesIO(b"%PDF-1.7\\nnot-a-valid-pdf")
    try:
        DocumentProcessor.validate_pdf(invalid)
    except ValueError as exc:
        assert "malformed" in str(exc).lower() or "safely inspected" in str(exc).lower()
    else:
        raise AssertionError("malformed PDF should be rejected")
    assert invalid.tell() == 0


def test_pdf_upload_rejects_encrypted_documents():
    from pypdf import PdfWriter
    from app.media.processors.document import DocumentProcessor

    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt("secret")
    output = io.BytesIO()
    writer.write(output)
    try:
        DocumentProcessor.validate_pdf(io.BytesIO(output.getvalue()))
    except ValueError as exc:
        assert "password-protected" in str(exc).lower()
    else:
        raise AssertionError("encrypted PDF should be rejected")


def test_pdf_upload_enforces_page_limit():
    from app.media.processors.document import DocumentProcessor

    payload = _valid_pdf_bytes(page_count=2)
    assert DocumentProcessor.validate_pdf(io.BytesIO(payload), max_pages=2) == 2
    try:
        DocumentProcessor.validate_pdf(io.BytesIO(payload), max_pages=1)
    except ValueError as exc:
        assert "page limit" in str(exc).lower()
    else:
        raise AssertionError("PDF over the page limit should be rejected")


def test_pdf_upload_rejects_document_open_javascript():
    from pypdf import PdfWriter
    from pypdf.actions import JavaScript
    from app.media.processors.document import DocumentProcessor

    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.add_open_action(JavaScript("app.alert('unsafe');"))
    output = io.BytesIO()
    writer.write(output)

    try:
        DocumentProcessor.validate_pdf(io.BytesIO(output.getvalue()))
    except ValueError as exc:
        message = str(exc).lower()
        assert (
            "automatic actions" in message
            or "scripts or embedded files" in message
        )
    else:
        raise AssertionError("PDF active content should be rejected")


def test_pdf_upload_does_not_close_the_callers_stream():
    from app.media.processors.document import DocumentProcessor

    source = io.BytesIO(_valid_pdf_bytes())
    assert DocumentProcessor.validate_pdf(source) == 1
    source.seek(0)
    assert source.read(5) == b"%PDF-"


def test_pdf_upload_enforces_actual_byte_limit():
    from app.media.processors.document import DocumentProcessor

    payload = _valid_pdf_bytes()
    try:
        DocumentProcessor.validate_pdf(io.BytesIO(payload), max_bytes=len(payload) - 1)
    except ValueError as exc:
        assert "exceeds the allowed size" in str(exc).lower()
    else:
        raise AssertionError("PDF over the byte limit should be rejected")
