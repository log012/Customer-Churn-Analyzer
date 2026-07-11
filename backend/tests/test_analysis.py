import pytest

from app.db.models import AnalysisRun, RiskScore
from app.services.analysis import run_analysis
from app.services.ingestion import ingest_csvs
from tests.conftest import make_customers_csv, make_transactions_csv

CUSTOMER_ROWS = [
    ["C1", "Asha Patel", "Mumbai", "2024-01-05", "a@x.com", "111", "Basic"],
    ["C2", "Ravi Shah", "Surat", "2026-06-01", "b@x.com", "222", "Premium"],  # signs up "in the future"
]
TRANSACTION_ROWS = [
    ["T1", "C1", "2024-02-01", "500", "grocery", "completed"],
    ["T2", "C1", "2026-05-01", "700", "grocery", "completed"],  # "future" relative to a backdated run
]


def _ingest(session, business_id):
    return ingest_csvs(
        session, business_id, make_customers_csv(CUSTOMER_ROWS), make_transactions_csv(TRANSACTION_ROWS)
    )


def test_run_analysis_records_a_completed_run(session, business):
    _ingest(session, business.id)

    run = run_analysis(session, business.id, analysis_date="2026-07-01")

    assert run.status == "complete"
    assert session.query(AnalysisRun).filter_by(id=run.id).count() == 1
    assert session.query(RiskScore).filter_by(run_id=run.id).count() == 2  # one per customer


def test_failed_run_is_marked_failed_with_no_orphaned_risk_scores(session, business, monkeypatch):
    _ingest(session, business.id)

    def _boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("app.services.analysis.features.build_features", _boom)

    with pytest.raises(RuntimeError):
        run_analysis(session, business.id, analysis_date="2026-07-01")

    run = session.query(AnalysisRun).filter_by(business_id=business.id).one()
    assert run.status == "failed"
    assert "boom" in run.error_message
    assert session.query(RiskScore).filter_by(run_id=run.id).count() == 0


def test_backdated_run_excludes_future_customers_and_transactions(session, business):
    _ingest(session, business.id)

    # analysis_date before C2 even signed up, and before T2 happened
    run = run_analysis(session, business.id, analysis_date="2026-01-01")

    scores = session.query(RiskScore).filter_by(run_id=run.id).all()
    assert len(scores) == 1  # only C1 existed by 2026-01-01

    c1_score = scores[0]
    assert c1_score.total_spend == 500.0  # T2 (2026-05-01) must not leak into this backdated run
