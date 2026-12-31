"""Bounded parsers for non-media user-supplied import files.

These helpers deliberately read a small, explicit maximum before invoking
CSV/XLSX parsers. XLSX is a ZIP container, so compressed upload size alone is
not an adequate resource limit.
"""

from __future__ import annotations

import csv
import io
import zipfile
from typing import Any


DEFAULT_CSV_MAX_BYTES = 2 * 1024 * 1024
DEFAULT_XLSX_MAX_BYTES = 5 * 1024 * 1024
DEFAULT_XLSX_MAX_UNCOMPRESSED_BYTES = 25 * 1024 * 1024
DEFAULT_XLSX_MAX_ENTRIES = 128
DEFAULT_MAX_IMPORT_COLUMNS = 32


def read_bounded_upload(file_storage: Any, *, max_bytes: int) -> bytes:
    """Read no more than max_bytes+1 bytes and reject empty/oversized uploads."""
    if max_bytes <= 0:
        raise ValueError("The upload size limit is not configured.")
    stream = getattr(file_storage, "stream", None)
    if stream is None or not callable(getattr(stream, "read", None)):
        raise ValueError("The uploaded file could not be read.")
    payload = stream.read(max_bytes + 1)
    if not isinstance(payload, (bytes, bytearray)):
        raise ValueError("The uploaded file content is invalid.")
    if len(payload) > max_bytes:
        raise ValueError(f"The uploaded file exceeds the {max_bytes // 1024} KiB limit.")
    if not payload:
        raise ValueError("The uploaded file is empty.")
    return bytes(payload)


def decode_bounded_csv(
    payload: bytes,
    *,
    max_data_rows: int,
    encoding: str = "utf-8-sig",
) -> tuple[list[str], list[list[str]]]:
    """Decode strict UTF-8 CSV and stop as soon as the row cap is exceeded."""
    if not payload or max_data_rows < 0:
        raise ValueError("The CSV upload is empty or its row limit is invalid.")
    try:
        text = payload.decode(encoding, errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError("The CSV file must use UTF-8 encoding.") from exc

    try:
        reader = csv.reader(io.StringIO(text, newline=""))
        headers = next(reader, None)
        if not headers:
            raise ValueError("The CSV file must contain a header row.")
        if len(headers) > DEFAULT_MAX_IMPORT_COLUMNS:
            raise ValueError("The CSV file contains too many columns.")

        rows: list[list[str]] = []
        for row in reader:
            if not row or all(not str(value or "").strip() for value in row):
                continue
            if len(rows) >= max_data_rows:
                raise ValueError(f"The CSV file exceeds the {max_data_rows}-row limit.")
            if len(row) != len(headers):
                raise ValueError("The CSV file contains rows with inconsistent column counts.")
            if len(row) > DEFAULT_MAX_IMPORT_COLUMNS:
                raise ValueError("The CSV file contains too many columns.")
            if any(len(str(value or "")) > 64 * 1024 for value in row):
                raise ValueError("A CSV cell exceeds the allowed size.")
            rows.append(row)
    except csv.Error as exc:
        raise ValueError("The CSV file is malformed.") from exc

    return [str(value or "").strip() for value in headers], rows


def _validate_xlsx_archive(
    payload: bytes,
    *,
    max_uncompressed_bytes: int = DEFAULT_XLSX_MAX_UNCOMPRESSED_BYTES,
    max_entries: int = DEFAULT_XLSX_MAX_ENTRIES,
) -> None:
    """Bound ZIP expansion and reject malformed, encrypted or unsafe archives."""
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            entries = archive.infolist()
            if not entries or len(entries) > max_entries:
                raise ValueError("The spreadsheet archive contains an invalid number of files.")

            total_uncompressed = 0
            required = {"[Content_Types].xml", "xl/workbook.xml"}
            names = set()
            for entry in entries:
                name = entry.filename
                normalized = name.replace("\\", "/")
                if (
                    normalized.startswith("/")
                    or any(part == ".." for part in normalized.split("/"))
                    or (len(normalized) >= 2 and normalized[1] == ":")
                ):
                    raise ValueError("The spreadsheet archive contains an unsafe path.")
                if entry.flag_bits & 0x1:
                    raise ValueError("Encrypted spreadsheet archives are not supported.")
                if entry.is_dir():
                    continue
                if normalized in names:
                    raise ValueError("The spreadsheet archive contains duplicate paths.")
                names.add(normalized)
                if normalized.lower().endswith("vbaproject.bin"):
                    raise ValueError("Macro-enabled spreadsheets are not supported.")
                total_uncompressed += entry.file_size
                if total_uncompressed > max_uncompressed_bytes:
                    raise ValueError("The expanded spreadsheet exceeds the allowed size.")
                if entry.file_size > 0 and entry.compress_size == 0:
                    raise ValueError("The spreadsheet archive has invalid compression metadata.")
                if entry.file_size > 1024 * 1024 and entry.file_size / max(1, entry.compress_size) > 200:
                    raise ValueError("The spreadsheet archive has an unsafe compression ratio.")

            if not required.issubset(names):
                raise ValueError("The uploaded file is not a valid XLSX workbook.")

            # Verify CRCs while the decompressed total is bounded above.
            bad_member = archive.testzip()
            if bad_member is not None:
                raise ValueError("The spreadsheet archive is damaged.")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("The spreadsheet archive is malformed or could not be inspected.") from exc


def decode_bounded_xlsx(
    payload: bytes,
    *,
    max_data_rows: int,
    max_uncompressed_bytes: int = DEFAULT_XLSX_MAX_UNCOMPRESSED_BYTES,
) -> tuple[list[Any], list[list[Any]]]:
    """Load only a bounded number of rows from a ZIP-screened XLSX workbook."""
    if not payload or max_data_rows < 0:
        raise ValueError("The spreadsheet upload is empty or its row limit is invalid.")
    _validate_xlsx_archive(
        payload,
        max_uncompressed_bytes=max_uncompressed_bytes,
    )

    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ValueError("XLSX uploads are not available on this server.") from exc

    workbook = None
    try:
        workbook = load_workbook(
            io.BytesIO(payload),
            read_only=True,
            data_only=True,
            keep_links=False,
        )
        worksheet = workbook.active
        # Read-only mode trusts worksheet dimension metadata. Reject an
        # attacker-controlled oversized dimension before iter_rows can expand
        # it into millions of blank cells.
        if worksheet.max_row is not None and worksheet.max_row > max_data_rows + 1:
            raise ValueError(f"The spreadsheet exceeds the {max_data_rows}-row limit.")
        if worksheet.max_column is not None and worksheet.max_column > DEFAULT_MAX_IMPORT_COLUMNS:
            raise ValueError("The spreadsheet contains too many columns.")
        iterator = worksheet.iter_rows(values_only=True)
        header = next(iterator, None)
        if not header:
            raise ValueError("The spreadsheet must contain a header row.")
        if len(header) > DEFAULT_MAX_IMPORT_COLUMNS:
            raise ValueError("The spreadsheet contains too many columns.")

        rows: list[list[Any]] = []
        for row in iterator:
            if len(rows) >= max_data_rows:
                if any(value is not None and str(value).strip() for value in row):
                    raise ValueError(f"The spreadsheet exceeds the {max_data_rows}-row limit.")
                continue
            if len(row) > DEFAULT_MAX_IMPORT_COLUMNS:
                raise ValueError("The spreadsheet contains too many columns.")
            if not any(value is not None and str(value).strip() for value in row):
                continue
            if len(row) != len(header):
                raise ValueError("The spreadsheet contains rows with inconsistent column counts.")
            if any(len(str(value or "")) > 64 * 1024 for value in row):
                raise ValueError("A spreadsheet cell exceeds the allowed size.")
            rows.append(list(row))
        return list(header), rows
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("The XLSX spreadsheet is malformed or cannot be read.") from exc
    finally:
        if workbook is not None:
            workbook.close()


def decode_bounded_tabular_upload(
    file_storage: Any,
    *,
    max_csv_bytes: int = DEFAULT_CSV_MAX_BYTES,
    max_xlsx_bytes: int = DEFAULT_XLSX_MAX_BYTES,
    max_data_rows: int,
) -> tuple[list[Any], list[list[Any]]]:
    """Select CSV/XLSX by filename suffix, then enforce real parser safeguards."""
    filename = str(getattr(file_storage, "filename", "") or "").lower()
    if filename.endswith(".csv"):
        payload = read_bounded_upload(file_storage, max_bytes=max_csv_bytes)
        return decode_bounded_csv(payload, max_data_rows=max_data_rows)
    if filename.endswith(".xlsx"):
        payload = read_bounded_upload(file_storage, max_bytes=max_xlsx_bytes)
        return decode_bounded_xlsx(payload, max_data_rows=max_data_rows)
    raise ValueError("Upload must be a CSV or XLSX file.")
