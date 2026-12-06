"""Parse an uploaded .xlsx into job rows using a portal's header mapping."""
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from openpyxl import load_workbook

from portals.models import StandardField, normalize_header

BLANK = "-"
TEXT_FIELDS = ["degree", "job_title", "specialty", "city", "state", "status"]
MAX_RATE = Decimal("99999999.99")
_RATE_RE = re.compile(r"^\d+(\.\d+)?$")


class ParseError(Exception):
    """Raised when the whole file must be rejected; message is shown to the user."""


@dataclass
class ParseResult:
    rows: list = field(default_factory=list)
    duplicates_skipped: int = 0
    missing_id_skipped: int = 0
    missing_columns: list = field(default_factory=list)  # mapped fields absent from the sheet
    extra_headers: list = field(default_factory=list)

    def stats(self):
        return {
            "job_count": len(self.rows),
            "duplicates_skipped": self.duplicates_skipped,
            "missing_id_skipped": self.missing_id_skipped,
            "missing_columns": self.missing_columns,
            "extra_headers": self.extra_headers,
        }


def clean_text(value):
    """Cell -> display text. Blank cells become '-'."""
    if value is None:
        return BLANK
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M") if (value.hour or value.minute) else value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    text = " ".join(str(value).split())
    return text or BLANK


def clean_job_id(value):
    """Return the job ID as text, or None when the cell is empty."""
    text = clean_text(value)
    return None if text == BLANK else text


def parse_rate(value):
    """Return a Decimal hourly rate, or None if the cell isn't a usable number.

    Accepts 55, 55.5, "$55", "1,200". Anything else (ranges, text, negatives) is invalid.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        raw = str(value)
    else:
        raw = str(value).strip().lstrip("$").replace(",", "").replace(" ", "")
    if not _RATE_RE.match(raw):
        return None
    try:
        rate = Decimal(raw).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return rate if rate <= MAX_RATE else None


def format_rate(value):
    """Plain numeric display: 55, 55.5, 55.25; '-' when missing."""
    if value in (None, "", BLANK):
        return BLANK
    try:
        text = format(Decimal(str(value)).normalize(), "f")
    except InvalidOperation:
        return BLANK
    return text


def parse_workbook(fileobj, mappings):
    """mappings: iterable of (source_header, standard_field). Returns ParseResult."""
    mappings = list(mappings)
    header_to_field = {normalize_header(h): f for h, f in mappings}
    if StandardField.JOB_ID not in header_to_field.values():
        raise ParseError("This portal has no Job ID column mapped. Ask an admin to fix its setup.")
    job_id_header = next(h for h, f in mappings if f == StandardField.JOB_ID)

    try:
        wb = load_workbook(fileobj, read_only=True, data_only=True)
    except Exception:
        raise ParseError("Could not read this file. Please upload a valid .xlsx file.")

    try:
        ws = wb.worksheets[0]
        if hasattr(ws, "reset_dimensions"):
            ws.reset_dimensions()
        row_iter = ws.iter_rows(values_only=True)
        try:
            header_row = next(row_iter)
        except StopIteration:
            raise ParseError("The file is empty.")

        col_field = {}  # column index -> standard field
        col_extra = {}  # column index -> original header text
        for idx, h in enumerate(header_row):
            if h is None or str(h).strip() == "":
                continue
            norm = normalize_header(h)
            f = header_to_field.get(norm)
            if f and f not in col_field.values():
                col_field[idx] = f
            else:
                col_extra[idx] = " ".join(str(h).split())

        found = set(col_field.values())
        if StandardField.JOB_ID not in found:
            raise ParseError(
                f"Column '{job_id_header}' (Job ID) was not found in row 1 of the file. "
                "Check that you picked the right portal."
            )

        result = ParseResult(
            missing_columns=sorted(set(header_to_field.values()) - found),
            extra_headers=list(col_extra.values()),
        )
        seen = set()
        for row in row_iter:
            if row is None or all(c is None or str(c).strip() == "" for c in row):
                continue  # blank line, not a data row
            record = {"job_id": None, "bill_rate": None}
            record.update({f: BLANK for f in TEXT_FIELDS})
            record["custom"] = {}
            extra = {}
            for idx, value in enumerate(row):
                if idx in col_field:
                    f = col_field[idx]
                    if f == StandardField.JOB_ID:
                        record["job_id"] = clean_job_id(value)
                    elif f == StandardField.BILL_RATE:
                        record["bill_rate"] = parse_rate(value)
                    elif f in TEXT_FIELDS:
                        record[f] = clean_text(value)
                    else:  # a mapping option added by an admin
                        record["custom"][f] = clean_text(value)
                elif idx in col_extra:
                    extra[col_extra[idx]] = clean_text(value)
            if record["job_id"] is None:
                result.missing_id_skipped += 1
                continue
            if record["job_id"] in seen:
                result.duplicates_skipped += 1
                continue
            seen.add(record["job_id"])
            record["bill_rate"] = None if record["bill_rate"] is None else str(record["bill_rate"])
            record["extra"] = extra
            result.rows.append(record)
        return result
    finally:
        wb.close()
