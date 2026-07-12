"""The 3-step column-mapper flow: guess -> confirm -> ingest.

Real billing exports never use our exact column names, so this module's
job is entirely about getting a messy source file into the shape
services.ingestion.ingest_csvs already expects - that function itself is
never modified; every guarantee it already has (idempotent upsert,
is_revenue logic, the dialect-aware insert) is inherited for free by
handing it a cleaned-up in-memory CSV instead of reimplementing anything.
"""
import hashlib
import io
import re

import pandas as pd
from sqlalchemy import select

from app.db.models import ColumnMapping, FileKind, Upload
from app.engine.cleaner import _parse_amount, _parse_dates
from app.engine.data_loader import REQUIRED_CUSTOMER_COLUMNS, REQUIRED_TRANSACTION_COLUMNS
from app.engine.errors import PipelineInputError
from app.services.ingestion import ingest_csvs

MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024  # 10MB - CSVs, not attachments
SAMPLE_ROWS = 20
TITLE_ROW_SEARCH_DEPTH = 5  # how many leading rows to try skipping
VALIDATION_SAMPLE_SIZE = 50
BAD_SAMPLE_ERROR_THRESHOLD = 0.2  # >20% unparseable in the sample -> hard error

# Order matters: fields are greedily assigned in this priority order, and a
# header claimed by an earlier field is removed from the pool so it can't
# also match a later one.
CUSTOMER_FIELD_SYNONYMS = {
    "customer_id": ["customer id", "cust id", "customer code", "client id", "party code", "account no", "member id"],
    "name": ["name", "customer name", "party name", "client name", "full name"],
    "city": ["city", "location", "town", "place"],
    "signup_date": [
        "signup date", "join date", "joining date", "registration date", "created date", "member since", "date joined",
    ],
    "email": ["email", "email address", "e-mail", "e mail"],
    "phone": ["phone", "mobile", "contact", "phone number", "mobile number", "contact number", "mobile no"],
    "plan": ["plan", "subscription", "tier", "membership", "package"],
}

# No separate "name" target field here, so - unlike customers - it's safe
# for customer_id's synonyms to include name/phone-shaped headers: a Tally-
# style export often has nothing but "Party Name" to identify who a
# transaction belongs to.
TRANSACTION_FIELD_SYNONYMS = {
    "transaction_id": [
        "transaction id", "txn id", "invoice no", "invoice number", "order id", "order no", "voucher no",
        "receipt no", "bill no", "order name", "order number",
    ],
    "customer_id": [
        "customer id", "cust id", "customer code", "party code", "account no", "phone", "mobile",
        "party name", "customer name", "client name", "email", "email address",
    ],
    "order_date": [
        "order date", "date", "bill date", "invoice date", "order dt", "txn date", "voucher date", "transaction date",
        "created at", "paid at",
    ],
    "amount": ["amount", "total", "price", "value", "net amount", "grand total", "total amount", "bill amount"],
    "category": ["category", "product category", "item category", "type", "product type"],
    "status": ["status", "order status", "payment status", "financial status"],
}

SYNONYMS = {FileKind.customers: CUSTOMER_FIELD_SYNONYMS, FileKind.transactions: TRANSACTION_FIELD_SYNONYMS}

# Fields that don't have a hard business meaning if absent - a placeholder
# beats rejecting the whole file over one cosmetic column. None means
# "leave it null" (already nullable in the DB); non-None means "fill every
# row with this and say so."
CUSTOMER_DEFAULTS = {"email": None, "phone": None, "city": "Unknown", "plan": "Unknown"}
TRANSACTION_DEFAULTS = {"category": "Uncategorized", "status": "completed"}

RANK_TO_LABEL = {3: "high", 2: "medium", 1: "low", 0: None}


def _normalize(header):
    return re.sub(r"[\s_\-]+", "", str(header).strip().lower())


def _words(header):
    return set(re.findall(r"[a-z0-9]+", str(header).lower()))


def _confidence_rank(header, synonyms_raw):
    """High: exact match after normalizing away spaces/case/punctuation.
    Medium: one is a substring of the other. Otherwise, word-level overlap
    (not raw character similarity) for a weak "low" signal - character-
    ratio similarity was tried first and rejected: "Customer ID" and
    "Customer Name" share an 8-character prefix and score >0.75 similar by
    SequenceMatcher despite being opposite in meaning, which greedily stole
    a real name column away from the actual `name` field in testing. Word
    sets {"customer","id"} vs {"customer","name"} correctly show only 1/3
    overlap instead."""
    header_norm = _normalize(header)
    header_words = _words(header)
    best_rank = 0
    for syn in synonyms_raw:
        syn_norm = _normalize(syn)
        if header_norm == syn_norm:
            return 3
        if syn_norm and (syn_norm in header_norm or header_norm in syn_norm):
            best_rank = max(best_rank, 2)
            continue
        syn_words = _words(syn)
        if header_words and syn_words:
            overlap = len(header_words & syn_words) / len(header_words | syn_words)
            if overlap >= 0.66:
                best_rank = max(best_rank, 2)
            elif overlap >= 0.4:
                best_rank = max(best_rank, 1)
    return best_rank


MIN_AUTO_ASSIGN_RANK = 2  # "medium" or better - a marginal "low" guess does more harm than
# good here, since wrongly claiming a header steals it from a field that might otherwise
# match it at high confidence (a real bug caught by the tally_style.csv fixture: a low-
# confidence fuzzy match on "Party Name" for transaction_id pre-empted customer_id's exact
# match on the same header).


def guess_mapping(headers, file_kind):
    """Greedy, deterministic best-match per field - the user reviews and
    can override every guess in step 2, so this only needs to be a good
    starting point, not perfect. Only medium+ confidence auto-assigns; a
    weak guess is left unmapped rather than risking a wrong, over-confident
    claim on a header another field needs."""
    synonyms_by_field = SYNONYMS[file_kind]
    available = list(headers)
    mapping = {}
    for field, synonyms in synonyms_by_field.items():
        best_header, best_rank = None, 0
        for header in available:
            rank = _confidence_rank(header, synonyms)
            if rank > best_rank:
                best_rank, best_header = rank, header
        if best_header is not None and best_rank >= MIN_AUTO_ASSIGN_RANK:
            mapping[field] = {"source_column": best_header, "confidence": RANK_TO_LABEL[best_rank]}
            available.remove(best_header)
        else:
            mapping[field] = {"source_column": None, "confidence": None}
    return mapping


def _header_row_score(headers, file_kind):
    synonyms_by_field = SYNONYMS[file_kind]
    return sum(
        1 for header in headers
        if any(_confidence_rank(header, syns) > 0 for syns in synonyms_by_field.values())
    )


def _detect_header_row(raw_content, file_kind):
    """Tries skiprows=0..4 and keeps whichever makes the most columns look
    like a real header for this file_kind - a title row or a row of mostly
    blank cells scores ~0, the real header scores several matches."""
    best = None
    for skip in range(TITLE_ROW_SEARCH_DEPTH):
        try:
            candidate = pd.read_csv(io.BytesIO(raw_content), skiprows=skip, nrows=SAMPLE_ROWS)
        except Exception:
            continue
        if candidate.shape[1] == 0:
            continue
        headers = [str(h) for h in candidate.columns]
        score = _header_row_score(headers, file_kind)
        if best is None or score > best[0]:
            best = (score, skip, headers)

    if best is None:
        candidate = pd.read_csv(io.BytesIO(raw_content), nrows=SAMPLE_ROWS)
        return 0, [str(h) for h in candidate.columns]
    _, skip, headers = best
    return skip, headers


def _header_signature(headers):
    normalized_sorted = sorted(_normalize(h) for h in headers)
    return hashlib.sha256("|".join(normalized_sorted).encode()).hexdigest()


def validate_upload_file(filename, raw_content):
    if not filename.lower().endswith(".csv"):
        raise PipelineInputError(f"'{filename}' isn't a CSV file. Please export as CSV and try again.")
    if len(raw_content) > MAX_UPLOAD_SIZE_BYTES:
        mb = MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)
        raise PipelineInputError(f"'{filename}' is too large (over {mb}MB). Please split it into smaller files.")
    if len(raw_content) == 0:
        raise PipelineInputError(f"'{filename}' is empty.")


def create_upload(session, business_id, file_kind, filename, raw_content):
    """Validates, detects the header row, guesses (or reuses a saved
    template for) the mapping, and stores it all as a new Upload row."""
    validate_upload_file(filename, raw_content)

    header_row_index, headers = _detect_header_row(raw_content, file_kind)
    signature = _header_signature(headers)

    template = session.execute(
        select(ColumnMapping).where(
            ColumnMapping.business_id == business_id,
            ColumnMapping.file_kind == file_kind,
            ColumnMapping.header_signature == signature,
        )
    ).scalar_one_or_none()

    applied_template = template is not None
    guessed_mapping = (
        {field: {"source_column": col, "confidence": "high"} for field, col in template.mapping.items()}
        if template is not None
        else guess_mapping(headers, file_kind)
    )

    upload = Upload(
        business_id=business_id,
        file_kind=file_kind,
        original_filename=filename,
        raw_content=raw_content,
        header_row_index=header_row_index,
        guessed_mapping=guessed_mapping,
        status="uploaded",
    )
    session.add(upload)
    session.commit()
    session.refresh(upload)
    return upload, applied_template


def get_preview(upload):
    """Re-parses the stored raw file on demand (cheap for small CSVs)
    rather than persisting a redundant copy of the sample rows."""
    df = pd.read_csv(io.BytesIO(upload.raw_content), skiprows=upload.header_row_index, nrows=SAMPLE_ROWS)
    headers = [str(h) for h in df.columns]
    sample_rows = df.astype(object).where(pd.notna(df), None).to_dict(orient="records")
    return headers, sample_rows


def _read_full(upload):
    return pd.read_csv(io.BytesIO(upload.raw_content), skiprows=upload.header_row_index)


def _validate_date_column(series):
    sample = series.dropna().head(VALIDATION_SAMPLE_SIZE)
    if sample.empty:
        return {"status": "error", "message": "That column has no values to check."}
    parsed = _parse_dates(sample.astype(str))
    bad = parsed.isna()
    if not bad.any():
        return {"status": "ok", "message": "All sample values look like valid dates."}
    example = sample[bad].iloc[0]
    message = f"{int(bad.sum())} of {len(sample)} sample values couldn't be read as dates - example: '{example}'."
    return {"status": "error" if bad.mean() > BAD_SAMPLE_ERROR_THRESHOLD else "warning", "message": message}


def _validate_amount_column(series):
    sample = series.dropna().head(VALIDATION_SAMPLE_SIZE)
    if sample.empty:
        return {"status": "error", "message": "That column has no values to check."}
    parsed = _parse_amount(sample.astype(str))
    bad = parsed.isna()
    if not bad.any():
        return {"status": "ok", "message": "All sample values look like valid amounts."}
    example = sample[bad].iloc[0]
    message = f"{int(bad.sum())} of {len(sample)} sample values couldn't be read as numbers - example: '{example}'."
    return {"status": "error" if bad.mean() > BAD_SAMPLE_ERROR_THRESHOLD else "warning", "message": message}


def validate_mapping(full_df, mapping, file_kind):
    """Per-field ok/warning/error + message. Never just 'invalid' - always
    a concrete reason and (for date/amount) a bad-value example, reusing
    app.engine.cleaner's own parsing rules rather than a second copy of
    them, so "would this pass cleaning" is answered by the same code that
    actually does the cleaning later."""
    results = {}

    if file_kind == FileKind.customers:
        if not mapping.get("customer_id") and not mapping.get("name"):
            results["customer_id"] = {
                "status": "error",
                "message": "Map either a Customer ID or a Name column so customers can be identified.",
            }
        date_col = mapping.get("signup_date")
        results["signup_date"] = (
            {"status": "error", "message": "'signup_date' is required - map a column for it."}
            if not date_col
            else _validate_date_column(full_df[date_col])
        )
    else:
        if not mapping.get("customer_id"):
            results["customer_id"] = {
                "status": "error",
                "message": "Map a column that identifies the customer (an ID, phone number, or name).",
            }
        date_col = mapping.get("order_date")
        results["order_date"] = (
            {"status": "error", "message": "'order_date' is required - map a column for it."}
            if not date_col
            else _validate_date_column(full_df[date_col])
        )
        amount_col = mapping.get("amount")
        results["amount"] = (
            {"status": "error", "message": "'amount' is required - map a column for it."}
            if not amount_col
            else _validate_amount_column(full_df[amount_col])
        )

    defaults = CUSTOMER_DEFAULTS if file_kind == FileKind.customers else TRANSACTION_DEFAULTS
    for field, source_col in mapping.items():
        if field in results:
            continue
        if source_col:
            results[field] = {"status": "ok", "message": f"Mapped to '{source_col}'."}
        elif field in defaults:
            default = defaults[field]
            message = "Not mapped - will be left blank." if default is None else f"Not mapped - will default to '{default}'."
            results[field] = {"status": "warning", "message": message}
        else:
            results[field] = {"status": "ok", "message": "Not mapped."}

    is_valid = not any(r["status"] == "error" for r in results.values())
    return results, is_valid


def confirm_mapping(session, upload, mapping):
    full_df = _read_full(upload)
    results, is_valid = validate_mapping(full_df, mapping, upload.file_kind)

    upload.confirmed_mapping = mapping
    upload.validation_results = results
    upload.status = "mapped" if is_valid else "uploaded"
    session.commit()

    if is_valid:
        headers = list(full_df.columns)
        existing = session.execute(
            select(ColumnMapping).where(
                ColumnMapping.business_id == upload.business_id,
                ColumnMapping.file_kind == upload.file_kind,
                ColumnMapping.header_signature == _header_signature(headers),
            )
        ).scalar_one_or_none()
        if existing is not None:
            existing.mapping = mapping
        else:
            session.add(
                ColumnMapping(
                    business_id=upload.business_id,
                    file_kind=upload.file_kind,
                    header_signature=_header_signature(headers),
                    mapping=mapping,
                )
            )
        session.commit()

    return results, is_valid


def _normalize_key(value):
    """Used for the customer_id join key. Whatever the source used - a real
    code, or a customer's name standing in for one - normalizing it the
    same way in both the customers and transactions files is what makes
    them link up even with minor whitespace/casing differences between the
    two exports."""
    if pd.isna(value):
        return value
    return re.sub(r"\s+", " ", str(value).strip()).lower()


def _derive_transaction_id(df):
    """Used when the source has no invoice/voucher number at all. Not a
    true unique id - just deterministic and stable across an unchanged
    file being re-uploaded (same customer+date+amount, in the same row
    order, hashes the same way each time), which is what idempotent
    re-ingestion needs."""
    key_basis = df["customer_id"].astype(str) + "|" + df["order_date"].astype(str) + "|" + df["amount"].astype(str)
    occurrence = key_basis.groupby(key_basis).cumcount().astype(str)
    combined = key_basis + "|" + occurrence
    return combined.apply(lambda s: hashlib.sha256(s.encode()).hexdigest()[:16])


def _apply_mapping(full_df, mapping, file_kind):
    """Renames+backfills a mapped DataFrame into exactly the columns
    app.engine expects. Returns (df, warnings)."""
    warnings = []
    result = pd.DataFrame(index=full_df.index)
    for field, source_col in mapping.items():
        result[field] = full_df[source_col] if source_col else None

    if file_kind == FileKind.customers:
        if result["customer_id"].isna().all():
            result["customer_id"] = result["name"]
            warnings.append(
                "No customer ID column found - used the customer name as the identifier instead. Two "
                "different customers who happen to share an exact name will be merged together; add a "
                "real ID column and re-upload if that's a problem."
            )
        result["customer_id"] = result["customer_id"].apply(_normalize_key)
        for field, default in CUSTOMER_DEFAULTS.items():
            if result[field].isna().all() and default is not None:
                result[field] = default
                warnings.append(f"No '{field}' column found - defaulted to '{default}' for every row.")
    else:
        result["customer_id"] = result["customer_id"].apply(_normalize_key)
        for field, default in TRANSACTION_DEFAULTS.items():
            if result[field].isna().all():
                result[field] = default
                warnings.append(f"No '{field}' column found - defaulted to '{default}' for every row.")
        if result["transaction_id"].isna().all():
            result["transaction_id"] = _derive_transaction_id(result)
            warnings.append(
                "No invoice/voucher number column found - generated a stable transaction ID from "
                "customer + date + amount instead."
            )

    return result, warnings


def _to_csv_buffer(df, required_columns):
    for col in required_columns:
        if col not in df.columns:
            df[col] = None
    buffer = io.BytesIO()
    df[list(required_columns)].to_csv(buffer, index=False)
    buffer.seek(0)
    return buffer


def ingest_pair(session, business_id, upload):
    """Finds the most recently mapped-and-not-yet-ingested upload of the
    *other* file_kind for this business and ingests both together -
    ingest_csvs fundamentally needs both files at once (orphan-transaction
    detection cross-references customer ids between them), so "ingest" is
    really a pair operation even though it's reached via a single upload's
    id. Raises PipelineInputError with a plain message if no pair exists yet."""
    other_kind = FileKind.transactions if upload.file_kind == FileKind.customers else FileKind.customers
    pair = session.execute(
        select(Upload)
        .where(Upload.business_id == business_id, Upload.file_kind == other_kind, Upload.status == "mapped")
        .order_by(Upload.created_at.desc())
    ).scalars().first()

    if pair is None:
        raise PipelineInputError(
            f"Upload and confirm the mapping for your {other_kind.value} file too before ingesting - "
            "both files are needed together."
        )

    customers_upload = upload if upload.file_kind == FileKind.customers else pair
    transactions_upload = upload if upload.file_kind == FileKind.transactions else pair

    customers_df, customer_warnings = _apply_mapping(
        _read_full(customers_upload), customers_upload.confirmed_mapping, FileKind.customers
    )
    transactions_df, transaction_warnings = _apply_mapping(
        _read_full(transactions_upload), transactions_upload.confirmed_mapping, FileKind.transactions
    )

    customers_buffer = _to_csv_buffer(customers_df, REQUIRED_CUSTOMER_COLUMNS)
    transactions_buffer = _to_csv_buffer(transactions_df, REQUIRED_TRANSACTION_COLUMNS)

    summary = ingest_csvs(session, business_id, customers_buffer, transactions_buffer)
    summary["mapping_warnings"] = customer_warnings + transaction_warnings

    customers_upload.status = "ingested"
    transactions_upload.status = "ingested"
    session.commit()

    return summary
