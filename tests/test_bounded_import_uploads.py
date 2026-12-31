"""Regression coverage for bounded CSV/XLSX upload parsing."""

import io
import zipfile

import pytest
from openpyxl import Workbook
from werkzeug.datastructures import FileStorage

from app.utils.bounded_imports import (
    decode_bounded_csv,
    decode_bounded_tabular_upload,
    decode_bounded_xlsx,
    read_bounded_upload,
)


def _file(payload: bytes, filename: str):
    return FileStorage(stream=io.BytesIO(payload), filename=filename)


def _xlsx(rows):
    workbook = Workbook()
    worksheet = workbook.active
    for row in rows:
        worksheet.append(row)
    output = io.BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


def test_bounded_upload_reads_only_limit_plus_one_and_rejects_oversized():
    upload = _file(b"123456", "list.csv")
    with pytest.raises(ValueError, match="exceeds"):
        read_bounded_upload(upload, max_bytes=5)


def test_csv_parser_accepts_utf8_bom_and_returns_bounded_rows():
    payload = "\ufeffname,email\nAlice,alice@example.com\nBob,bob@example.com\n".encode("utf-8")
    headers, rows = decode_bounded_csv(payload, max_data_rows=2)
    assert headers == ["name", "email"]
    assert rows == [
        ["Alice", "alice@example.com"],
        ["Bob", "bob@example.com"],
    ]


def test_csv_parser_rejects_invalid_utf8():
    with pytest.raises(ValueError, match="UTF-8"):
        decode_bounded_csv(b"name,email\nAlice,\xff\n", max_data_rows=10)


def test_csv_parser_rejects_excess_rows_instead_of_truncating():
    with pytest.raises(ValueError, match="row limit"):
        decode_bounded_csv(b"name,email\nA,a@x.test\nB,b@x.test\n", max_data_rows=1)


def test_csv_parser_rejects_excessive_column_count():
    payload = (",".join(f"c{i}" for i in range(33)) + "\n").encode()
    with pytest.raises(ValueError, match="too many columns"):
        decode_bounded_csv(payload, max_data_rows=10)


def test_xlsx_parser_accepts_small_workbook():
    payload = _xlsx([
        ["name", "email"],
        ["Alice", "alice@example.com"],
        ["Bob", "bob@example.com"],
    ])
    headers, rows = decode_bounded_xlsx(payload, max_data_rows=2)
    assert headers == ["name", "email"]
    assert rows == [
        ["Alice", "alice@example.com"],
        ["Bob", "bob@example.com"],
    ]


def test_xlsx_parser_rejects_more_rows_than_allowed():
    payload = _xlsx([
        ["name", "email"],
        ["Alice", "alice@example.com"],
        ["Bob", "bob@example.com"],
    ])
    with pytest.raises(ValueError, match="row limit"):
        decode_bounded_xlsx(payload, max_data_rows=1)


def test_xlsx_parser_rejects_oversized_declared_worksheet_dimensions():
    payload = _xlsx([["name", "email"], ["Alice", "alice@example.com"]])
    # Patch the worksheet dimension in the ZIP payload to an enormous range.
    source = zipfile.ZipFile(io.BytesIO(payload))
    output = io.BytesIO()
    with source, zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename == "xl/worksheets/sheet1.xml":
                data = data.replace(b'ref="A1:B2"', b'ref="A1:XFD1048576"')
            target.writestr(info.filename, data)
    with pytest.raises(ValueError, match="row limit|columns"):
        decode_bounded_xlsx(output.getvalue(), max_data_rows=10)


def test_xlsx_parser_rejects_zip_bomb_compression_ratio():
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", b"x" * (2 * 1024 * 1024))
        archive.writestr("xl/workbook.xml", b"workbook")
        archive.writestr("xl/worksheets/sheet1.xml", b"sheet")
    with pytest.raises(ValueError, match="compression ratio|expanded"):
        decode_bounded_xlsx(payload.getvalue(), max_data_rows=10)


def test_xlsx_parser_rejects_duplicate_archive_members():
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", b"types")
        archive.writestr("xl/workbook.xml", b"workbook")
        archive.writestr("xl/worksheets/sheet1.xml", b"sheet")
        archive.writestr("xl/workbook.xml", b"overridden")
    with pytest.raises(ValueError, match="duplicate"):
        decode_bounded_xlsx(payload.getvalue(), max_data_rows=10)


def test_tabular_parser_rejects_unknown_extension():
    upload = _file(b"name,email\nAlice,alice@example.com\n", "roster.xls")
    with pytest.raises(ValueError, match="CSV or XLSX"):
        decode_bounded_tabular_upload(upload, max_data_rows=10)


def test_csv_parser_rejects_inconsistent_row_width():
    with pytest.raises(ValueError, match="inconsistent column counts"):
        decode_bounded_csv(b"name,email\nAlice,alice@example.com,unexpected\n", max_data_rows=10)


def test_csv_parser_rejects_oversized_cell():
    payload = ("name,email\n" + ("A" * (64 * 1024 + 1)) + ",a@example.com\n").encode()
    with pytest.raises(ValueError, match="cell exceeds"):
        decode_bounded_csv(payload, max_data_rows=10)
