"""Column mapper tests: the three realistic messy-export fixtures (Tally-
style, Shopify-style, a title-row export), the name-only-customer-id and
title-row cases the playbook specifically calls out as what real pilot data
will throw at us, a genuinely bad mapping failing with a clear message, and
a saved template auto-applying on a second upload with identical headers.
"""
from pathlib import Path

import pytest

from app.db.models import Customer, Transaction
from app.services.uploads import _detect_header_row, guess_mapping
from app.db.models import FileKind

FIXTURES_DIR = Path(__file__).parent / "fixtures"

REGISTER_PAYLOAD = {
    "email": "shopowner@example.com",
    "password": "correct-horse-battery-staple",
    "full_name": "Shop Owner",
    "business_name": "Corner Store",
}


def _read_fixture(name):
    return (FIXTURES_DIR / name).read_bytes()


# --- Direct unit tests: guessing + title-row detection (no DB/HTTP needed) --


def test_tally_style_guesses_name_as_customer_key_not_transaction_id():
    """Regression test for a real bug caught while building this: a low-
    confidence fuzzy match on "Party Name" for transaction_id used to
    pre-empt customer_id's exact match on the same header."""
    header_row, headers = _detect_header_row(_read_fixture("tally_style.csv"), FileKind.transactions)
    mapping = guess_mapping(headers, FileKind.transactions)

    assert header_row == 0
    assert mapping["customer_id"] == {"source_column": "Party Name", "confidence": "high"}
    assert mapping["order_date"] == {"source_column": "Voucher Date", "confidence": "high"}
    assert mapping["amount"] == {"source_column": "Amount", "confidence": "high"}
    assert mapping["transaction_id"]["source_column"] is None  # no invoice/voucher no. column exists


def test_shopify_style_guesses_email_as_customer_key():
    _header_row, headers = _detect_header_row(_read_fixture("shopify_style.csv"), FileKind.transactions)
    mapping = guess_mapping(headers, FileKind.transactions)

    assert mapping["customer_id"] == {"source_column": "Email", "confidence": "high"}
    assert mapping["order_date"] == {"source_column": "Created at", "confidence": "high"}
    assert mapping["amount"] == {"source_column": "Total", "confidence": "high"}
    assert mapping["status"] == {"source_column": "Financial Status", "confidence": "high"}


def test_title_row_is_detected_and_the_real_header_recovered():
    header_row, headers = _detect_header_row(_read_fixture("messy_with_title_row.csv"), FileKind.transactions)

    assert header_row == 1  # the title row (index 0) is skipped
    assert headers[:4] == ["Order ID", "Order Date", "Customer Name", "Amount"]

    mapping = guess_mapping(headers, FileKind.transactions)
    assert mapping["transaction_id"] == {"source_column": "Order ID", "confidence": "high"}
    assert mapping["customer_id"] == {"source_column": "Customer Name", "confidence": "high"}


# --- Full HTTP-level flow: upload -> confirm -> ingest -----------------------


def _register_and_login(client):
    client.post("/auth/register", json=REGISTER_PAYLOAD)


def _upload(client, filename, content, file_kind):
    response = client.post(
        "/api/uploads",
        files={"file": (filename, content, "text/csv")},
        data={"file_kind": file_kind},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_name_only_customer_id_flow_end_to_end_and_is_idempotent(client):
    """The two cases the playbook singles out as what real pilot data will
    throw at us, together: neither file has a customer_id column, only
    names - and re-uploading the exact same two files must not duplicate
    anything."""
    _register_and_login(client)

    customers_csv = (
        b"Customer Name,City,Join Date\n"
        b"Priya Shah,Mumbai,2023-05-01\n"
        b"Rohan Mehta,Surat,2023-06-15\n"
    )
    transactions_csv = _read_fixture("tally_style.csv")

    # guessed_mapping in the response is {field: {"source_column":..,"confidence":..}} -
    # flatten it to {field: source_column} for the confirm-mapping request body.
    def _flatten(guessed_mapping):
        return {field: guess["source_column"] for field, guess in guessed_mapping.items()}

    for round_number in (1, 2):
        c_upload = _upload(client, "customers.csv", customers_csv, "customers")
        t_upload = _upload(client, "transactions.csv", transactions_csv, "transactions")

        c_mapping = _flatten(c_upload["guessed_mapping"])
        t_mapping = _flatten(t_upload["guessed_mapping"])

        c_confirm = client.post(f"/api/uploads/{c_upload['upload_id']}/mapping", json={"mapping": c_mapping})
        assert c_confirm.status_code == 200, c_confirm.text
        assert c_confirm.json()["is_valid"], c_confirm.json()

        t_confirm = client.post(f"/api/uploads/{t_upload['upload_id']}/mapping", json={"mapping": t_mapping})
        assert t_confirm.status_code == 200, t_confirm.text
        assert t_confirm.json()["is_valid"], t_confirm.json()

        ingest_response = client.post(f"/api/uploads/{t_upload['upload_id']}/ingest")
        assert ingest_response.status_code == 200, ingest_response.text
        summary = ingest_response.json()

        assert summary["customers_out"] == 2
        assert summary["transactions_out"] == 4
        assert any("customer name as the identifier" in w for w in summary["mapping_warnings"])
        assert any("transaction ID" in w for w in summary["mapping_warnings"])
        assert any("'plan'" in w for w in summary["mapping_warnings"])

        with client.db_session_factory() as session:
            business_id = client.get("/auth/me").json()["businesses"][0]["business_id"]
            customer_count = session.query(Customer).filter_by(business_id=business_id).count()
            transaction_count = session.query(Transaction).filter_by(business_id=business_id).count()
        assert customer_count == 2, f"round {round_number}: expected 2 customers, no duplicates on re-ingest"
        assert transaction_count == 4, f"round {round_number}: expected 4 transactions, no duplicates on re-ingest"


def test_bad_mapping_fails_with_a_clear_message_not_a_crash(client):
    _register_and_login(client)
    upload = _upload(client, "transactions.csv", _read_fixture("tally_style.csv"), "transactions")

    bad_mapping = {
        "transaction_id": None,
        "customer_id": "Party Name",
        "order_date": "Voucher Date",
        "amount": "Voucher Date",  # deliberately wrong: a date column, not a number
        "category": None,
        "status": None,
    }
    response = client.post(f"/api/uploads/{upload['upload_id']}/mapping", json={"mapping": bad_mapping})

    assert response.status_code == 200
    body = response.json()
    assert body["is_valid"] is False
    assert body["results"]["amount"]["status"] == "error"
    assert "Voucher Date" not in body["results"]["amount"]["message"] or "couldn't be read as numbers" in body["results"]["amount"]["message"]
    assert "couldn't be read as numbers" in body["results"]["amount"]["message"]


def test_saved_template_auto_applies_on_a_second_upload_with_identical_headers(client):
    _register_and_login(client)
    first = _upload(client, "transactions.csv", _read_fixture("tally_style.csv"), "transactions")
    assert first["applied_saved_template"] is False

    confirmed_mapping = {field: g["source_column"] for field, g in first["guessed_mapping"].items()}
    confirm = client.post(f"/api/uploads/{first['upload_id']}/mapping", json={"mapping": confirmed_mapping})
    assert confirm.json()["is_valid"]

    # A second, different file with the exact same header shape.
    second_file = (
        b"Party Name,Voucher Date,Amount\n"
        b"Karan Joshi,05-04-2024,999\n"
    )
    second = _upload(client, "transactions2.csv", second_file, "transactions")

    assert second["applied_saved_template"] is True
    assert second["guessed_mapping"]["customer_id"]["source_column"] == "Party Name"
    assert second["guessed_mapping"]["customer_id"]["confidence"] == "high"
