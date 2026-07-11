import pandas as pd

from app.engine.cleaner import clean


def _customers(rows):
    return pd.DataFrame(rows, columns=["customer_id", "name", "city", "signup_date", "email", "phone", "plan"])


def _transactions(rows):
    return pd.DataFrame(rows, columns=["transaction_id", "customer_id", "order_date", "amount", "category", "status"])


def test_parses_mixed_date_formats(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    customers = _customers([
        ["C1", "Asha", "Mumbai", "2024-01-05", "a@x.com", "111", "Basic"],
        ["C2", "Ravi", "Surat", "05/01/2024", "b@x.com", "222", "Basic"],  # day-first: 5 Jan
    ])
    transactions = _transactions([
        ["T1", "C1", "10/03/2024", "100", "grocery", "completed"],  # day-first: 10 March
        ["T2", "C2", "2024-03-10", "200", "grocery", "completed"],
    ])

    clean_customers, clean_transactions, _ = clean(customers, transactions)

    assert clean_customers.set_index("customer_id").loc["C2", "signup_date"] == pd.Timestamp("2024-01-05")
    assert clean_transactions.set_index("transaction_id").loc["T1", "order_date"] == pd.Timestamp("2024-03-10")


def test_strips_currency_symbols_and_whitespace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    customers = _customers([["C1", "Asha", "Mumbai", "2024-01-05", "a@x.com", "111", "Basic"]])
    transactions = _transactions([
        ["T1", "C1", "2024-01-10", "₹1,234.50", "grocery", "completed"],
        ["T2", "C1", "2024-01-11", "  500  ", "grocery", "completed"],
    ])

    _, clean_transactions, _ = clean(customers, transactions)

    amounts = clean_transactions.set_index("transaction_id")["amount"]
    assert amounts["T1"] == 1234.50
    assert amounts["T2"] == 500.0


def test_missing_amount_is_kept_not_dropped(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    customers = _customers([["C1", "Asha", "Mumbai", "2024-01-05", "a@x.com", "111", "Basic"]])
    transactions = _transactions([
        ["T1", "C1", "2024-01-10", "", "grocery", "completed"],
    ])

    _, clean_transactions, log = clean(customers, transactions)

    assert len(clean_transactions) == 1
    assert pd.isna(clean_transactions.iloc[0]["amount"])
    assert any("no usable amount" in line for line in log)


def test_refunds_and_cancellations_are_kept(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    customers = _customers([["C1", "Asha", "Mumbai", "2024-01-05", "a@x.com", "111", "Basic"]])
    transactions = _transactions([
        ["T1", "C1", "2024-01-10", "100", "grocery", "  Refunded "],
        ["T2", "C1", "2024-01-11", "200", "grocery", "CANCELLED"],
        ["T3", "C1", "2024-01-12", "300", "grocery", "completed"],
    ])

    _, clean_transactions, _ = clean(customers, transactions)

    assert len(clean_transactions) == 3
    assert set(clean_transactions["status"]) == {"refunded", "cancelled", "completed"}


def test_orphan_transactions_are_removed_and_saved(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    customers = _customers([["C1", "Asha", "Mumbai", "2024-01-05", "a@x.com", "111", "Basic"]])
    transactions = _transactions([
        ["T1", "C1", "2024-01-10", "100", "grocery", "completed"],
        ["T2", "C_UNKNOWN", "2024-01-11", "200", "grocery", "completed"],
    ])

    _, clean_transactions, log = clean(customers, transactions)

    assert len(clean_transactions) == 1
    assert "C_UNKNOWN" not in clean_transactions["customer_id"].values
    assert (tmp_path / "data" / "processed" / "orphan_transactions.csv").exists()
    assert any("orphan transactions" in line for line in log)


def test_duplicate_transaction_rows_are_dropped(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    customers = _customers([["C1", "Asha", "Mumbai", "2024-01-05", "a@x.com", "111", "Basic"]])
    transactions = _transactions([
        ["T1", "C1", "2024-01-10", "100", "grocery", "completed"],
        ["T1", "C1", "2024-01-10", "100", "grocery", "completed"],  # exact duplicate row
    ])

    _, clean_transactions, _ = clean(customers, transactions)

    assert len(clean_transactions) == 1


def test_duplicate_customer_id_keeps_more_complete_row(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    customers = _customers([
        ["C1", "ASHA PATEL", "Mumbai", "2024-01-05", None, None, "Basic"],
        ["C1", "Asha Patel", "Mumbai", "2024-01-05", "a@x.com", "111", "Basic"],
    ])
    transactions = _transactions([["T1", "C1", "2024-01-10", "100", "grocery", "completed"]])

    clean_customers, _, log = clean(customers, transactions)

    assert len(clean_customers) == 1
    assert clean_customers.iloc[0]["email"] == "a@x.com"
    assert any("duplicate customer_ids" in line for line in log)
