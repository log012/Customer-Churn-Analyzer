"""The 6 business-data endpoints. Every one depends on get_current_business
(or require_role, which itself depends on it) - never a business_id from
the client - and every resource-by-id lookup goes through a query already
scoped by that business_id (app/services/queries.py), so a foreign id
resolves to 404 exactly like a missing one. Routers stay thin: all the
actual work is the existing, unchanged services/engine.
"""
import datetime
import tempfile

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.schemas import (
    CityRevenue,
    CreateRunRequest,
    CustomerDetailOut,
    DashboardOut,
    PaginatedScoresOut,
    RiskLevelCount,
    RunOut,
    ScoreCount,
    ScoreHistoryEntryOut,
    ScoreRowOut,
    TransactionOut,
)
from app.core.dependencies import get_current_business, get_current_user, get_db, require_role
from app.db.models import AnalysisRun, Role, User
from app.engine.report import export as export_excel
from app.services import analysis, audit, queries

router = APIRouter(prefix="/api", tags=["business"])


def _run_history_to_out(history_df: pd.DataFrame) -> list[RunOut]:
    return [
        RunOut(
            run_id=int(row.run_id),
            run_at=row.run_at,
            analysis_date=row.analysis_date,
            status=row.status,
            low=int(row.Low),
            medium=int(row.Medium),
            high=int(row.High),
            revenue_at_risk=float(row.revenue_at_risk),
        )
        for row in history_df.itertuples()
    ]


@router.get("/dashboard/latest", response_model=DashboardOut)
def dashboard_latest(business_and_role=Depends(get_current_business), db: Session = Depends(get_db)):
    business, _role = business_and_role
    run = queries.latest_run(db, business.id)
    if run is None:
        raise HTTPException(status_code=404, detail="No analysis has been run yet")

    scores = queries.scores_for_run(db, run.id, business.id)
    total_at_risk, by_city = queries.revenue_at_risk(db, run.id, business.id)

    counts = scores["risk_level"].value_counts()
    risk_counts = {level: int(counts.get(level, 0)) for level in ("Low", "Medium", "High")}
    score_counts = scores["risk_score"].value_counts().reindex(range(11), fill_value=0)

    return DashboardOut(
        run_id=run.id,
        analysis_date=run.analysis_date,
        total_customers=len(scores),
        risk_counts=risk_counts,
        revenue_at_risk=total_at_risk,
        risk_distribution=[RiskLevelCount(level=level, count=count) for level, count in risk_counts.items()],
        revenue_by_city=[CityRevenue(city=city, revenue=float(rev)) for city, rev in by_city.items()],
        score_histogram=[ScoreCount(score=int(s), count=int(c)) for s, c in score_counts.items()],
    )


@router.get("/runs", response_model=list[RunOut])
def list_runs(business_and_role=Depends(get_current_business), db: Session = Depends(get_db)):
    business, _role = business_and_role
    return _run_history_to_out(queries.run_history_with_revenue(db, business.id))


@router.post("/runs", response_model=RunOut, status_code=201)
def create_run(
    payload: CreateRunRequest,
    business_and_role=Depends(require_role(Role.owner, Role.analyst)),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    business, _role = business_and_role
    try:
        run = analysis.run_analysis(db, business.id, analysis_date=payload.analysis_date)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Analysis failed: {exc}") from exc

    audit.log_event(
        db, business_id=business.id, user_id=user.id, action="run_analysis",
        detail=f"Ran analysis (run #{run.id}) as of {run.analysis_date}",
    )

    scores = queries.scores_for_run(db, run.id, business.id)
    counts = scores["risk_level"].value_counts()
    total_at_risk, _by_city = queries.revenue_at_risk(db, run.id, business.id)
    return RunOut(
        run_id=run.id,
        run_at=run.run_at,
        analysis_date=run.analysis_date,
        status=run.status,
        low=int(counts.get("Low", 0)),
        medium=int(counts.get("Medium", 0)),
        high=int(counts.get("High", 0)),
        revenue_at_risk=total_at_risk,
    )


@router.get("/runs/{run_id}/scores", response_model=PaginatedScoresOut)
def run_scores(
    run_id: int,
    risk_level: str | None = None,
    city: str | None = None,
    search: str | None = None,
    limit: int = Query(queries.DEFAULT_PAGE_SIZE, ge=1, le=queries.MAX_PAGE_SIZE),
    offset: int = Query(0, ge=0),
    business_and_role=Depends(get_current_business),
    db: Session = Depends(get_db),
):
    business, _role = business_and_role

    # Checked directly (rather than inferring from an empty result) so a
    # legitimately-empty page (a real run with no rows matching the
    # filters) can't be confused with "this run belongs to someone else."
    run = db.get(AnalysisRun, run_id)
    if run is None or run.business_id != business.id:
        raise HTTPException(status_code=404, detail="Run not found")

    df, total = queries.scores_for_run_paginated(
        db, run_id, business.id, risk_level=risk_level, city=city, search=search, limit=limit, offset=offset
    )
    items = [ScoreRowOut(**row) for row in df.to_dict(orient="records")]
    return PaginatedScoresOut(total=total, limit=limit, offset=offset, items=items)


@router.get("/customers/{customer_id}", response_model=CustomerDetailOut)
def customer_detail_endpoint(
    customer_id: int, business_and_role=Depends(get_current_business), db: Session = Depends(get_db)
):
    business, _role = business_and_role
    detail = queries.customer_detail(db, customer_id, business.id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    customer = detail["customer"]
    score_history_df = detail["score_history"]

    if score_history_df.empty:
        tenure_days = (datetime.date.today() - customer.signup_date).days
        risk_score = risk_level = suggested_action = None
        why = []
    else:
        current = score_history_df.iloc[-1]  # most recent run this customer was scored in
        tenure_days = (pd.Timestamp(current["analysis_date"]) - pd.Timestamp(customer.signup_date)).days
        risk_score = int(current["risk_score"])
        risk_level = current["risk_level"]
        suggested_action = current["suggested_action"]
        why = queries.explain_score(
            current["recency_days"], current["frequency_trend"], current["spend_trend"], tenure_days, current["refund_rate"]
        )

    return CustomerDetailOut(
        customer_id=customer.id,
        name=customer.name,
        city=customer.city,
        plan=customer.plan,
        signup_date=customer.signup_date,
        tenure_days=tenure_days,
        risk_score=risk_score,
        risk_level=risk_level,
        suggested_action=suggested_action,
        why=why,
        transactions=[TransactionOut.model_validate(row) for row in detail["transactions"].itertuples()],
        score_history=[
            ScoreHistoryEntryOut(
                run_at=row.run_at, analysis_date=row.analysis_date, risk_score=row.risk_score, risk_level=row.risk_level
            )
            for row in score_history_df.itertuples()
        ],
    )


@router.get("/history", response_model=list[RunOut])
def history(business_and_role=Depends(get_current_business), db: Session = Depends(get_db)):
    business, _role = business_and_role
    return _run_history_to_out(queries.run_history_with_revenue(db, business.id))


@router.get("/report/latest.xlsx")
def latest_report(business_and_role=Depends(get_current_business), db: Session = Depends(get_db)):
    business, _role = business_and_role
    run = queries.latest_run(db, business.id)
    if run is None:
        raise HTTPException(status_code=404, detail="No analysis has been run yet")

    scores = queries.scores_for_run(db, run.id, business.id)
    transactions = queries.transactions_for_business(db, business.id)

    with tempfile.TemporaryDirectory() as tmp_dir:
        xlsx_path = export_excel(scores, transactions, tmp_dir, analysis_date=run.analysis_date)
        with open(xlsx_path, "rb") as f:
            content = f.read()

    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=at_risk_customers.xlsx"},
    )
