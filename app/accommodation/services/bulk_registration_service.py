"""Safe parsing and validation for delegated guest roster uploads."""

from app.utils.bounded_imports import decode_bounded_tabular_upload
from app.accommodation.services.registration_service import RegistrationService


class BulkRegistrationService:
    """Parse bounded CSV/XLSX uploads and persist through the canonical service."""

    REQUIRED_COLUMNS = {"name", "email", "phone", "id_document_type", "id_document_number"}
    MAX_IMPORT_ROWS = 1000

    @classmethod
    def parse(cls, file_storage, *, max_rows=None):
        headers, rows = decode_bounded_tabular_upload(
            file_storage,
            max_csv_bytes=2 * 1024 * 1024,
            max_xlsx_bytes=5 * 1024 * 1024,
            max_data_rows=cls.MAX_IMPORT_ROWS if max_rows is None else max_rows,
        )
        normalized_headers = [str(value or "").strip().lower() for value in headers]
        if len(normalized_headers) != len(set(normalized_headers)):
            raise ValueError("The upload contains duplicate columns.")
        missing = cls.REQUIRED_COLUMNS - set(normalized_headers)
        if missing:
            raise ValueError("Missing columns: " + ", ".join(sorted(missing)))

        parsed_rows = []
        for row in rows:
            record = {
                header: str(value or "").strip()
                for header, value in zip(normalized_headers, row)
            }
            if not any(record.values()):
                continue
            parsed_rows.append(record)
        return parsed_rows

    @classmethod
    def import_file(cls, booking, file_storage):
        remaining = max(
            0,
            int(booking.num_guests or 1) - RegistrationService.active_count(booking.id),
        )
        max_rows = min(remaining, cls.MAX_IMPORT_ROWS)
        rows = cls.parse(file_storage, max_rows=max_rows)
        if len(rows) > remaining:
            raise ValueError("Upload exceeds the remaining registration capacity.")
        return RegistrationService.bulk_create(booking, rows)
