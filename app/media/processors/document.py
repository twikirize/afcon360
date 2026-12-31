"""Safe validation and storage processing for uploaded PDF documents."""

from __future__ import annotations

import io
import logging
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_MAX_PDF_PAGES = 100
PDF_ROOT_OBJECT_RECOVERY_LIMIT = 10_000
PDF_XREF_MAXIMUM_ENTRIES = 100_000


class DocumentProcessor:
    """Validate PDFs before persistence and generate application-owned previews."""

    @classmethod
    def validate_pdf(
        cls,
        file_obj: Any,
        *,
        max_pages: int = DEFAULT_MAX_PDF_PAGES,
        max_bytes: int = 10 * 1024 * 1024,
    ) -> int:
        """Validate PDF structure and refuse encrypted, active, or oversized PDFs.

        Antivirus scanning is performed before this function by MediaService.
        pypdf object-recovery and cross-reference limits bound parser traversal;
        input byte limits are enforced by the module upload policy.
        """
        if max_pages < 1:
            raise ValueError("The PDF page limit is not configured.")

        if max_bytes <= 0:
            raise ValueError("The PDF byte limit is not configured.")

        reader = None
        try:
            file_obj.seek(0)
            content = file_obj.read(max_bytes + 1)
            if not isinstance(content, (bytes, bytearray)) or len(content) > max_bytes:
                raise ValueError("The PDF document exceeds the allowed size.")
            from pypdf import PdfReader

            # Parse an in-memory bounded copy. PdfReader.close() must not close
            # the caller's FileStorage or OCI spool stream.
            reader = PdfReader(
                io.BytesIO(content),
                strict=False,
                root_object_recovery_limit=PDF_ROOT_OBJECT_RECOVERY_LIMIT,
                xref_stream_maximum_entries=PDF_XREF_MAXIMUM_ENTRIES,
                xref_rebuild_maximum_entries=PDF_XREF_MAXIMUM_ENTRIES,
            )
            if reader.is_encrypted:
                raise ValueError("Password-protected PDF documents are not supported.")

            root = reader.trailer.get("/Root")
            if root is None:
                raise ValueError("The PDF document is missing its catalog.")
            root = root.get_object()

            # Evidence documents do not need document-open scripts, automatic
            # actions or embedded attachments. Reject these active-content paths.
            if "/OpenAction" in root or "/AA" in root:
                raise ValueError("PDF documents containing automatic actions are not supported.")

            names = root.get("/Names")
            if names is not None:
                names = names.get_object()
                if "/JavaScript" in names or "/EmbeddedFiles" in names:
                    raise ValueError("PDF documents containing scripts or embedded files are not supported.")

            pages = reader.pages
            page_count = len(pages)
            if page_count < 1:
                raise ValueError("The PDF document must contain at least one page.")
            if page_count > max_pages:
                raise ValueError(f"The PDF document exceeds the {max_pages}-page limit.")

            # Reject annotations that carry actions; ordinary printable page
            # content is still accepted.
            for page in pages:
                annotations = page.get("/Annots")
                if annotations is None:
                    continue
                for annotation_ref in annotations:
                    annotation = annotation_ref.get_object()
                    if "/A" in annotation or "/AA" in annotation:
                        raise ValueError("PDF documents containing active annotations are not supported.")

            return page_count
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("The uploaded PDF is malformed or cannot be safely inspected.") from exc
        finally:
            if reader is not None:
                try:
                    reader.close()
                except Exception:
                    logger.debug("PDF reader cleanup failed", exc_info=True)
            try:
                file_obj.seek(0)
            except Exception:
                pass

    @classmethod
    def process(
        cls,
        file_obj,
        storage_key_prefix: str,
        backend,
        *,
        max_bytes: int = 10 * 1024 * 1024,
    ) -> dict:
        """Validate again in the worker, then store the unchanged PDF original."""
        page_count = cls.validate_pdf(file_obj, max_bytes=max_bytes)
        logger.info("Validated PDF with %s pages", page_count)

        file_obj.seek(0)
        content = file_obj.read()
        file_obj.seek(0)

        original_key = f"{storage_key_prefix}_original.pdf"
        original_url = backend.save(file_obj, original_key, "application/pdf")
        return {
            "original": original_url,
            "tiny": original_url,
        }
