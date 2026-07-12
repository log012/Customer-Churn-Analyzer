"""Pydantic response models for the business-data endpoints (api/business.py).
Auth's own request/response models stay in api/auth.py - these are unrelated
to login/session concerns.
"""
import datetime

from pydantic import BaseModel, ConfigDict


class CreateRunRequest(BaseModel):
    analysis_date: datetime.date | None = None


class RiskLevelCount(BaseModel):
    level: str
    count: int


class CityRevenue(BaseModel):
    city: str
    revenue: float


class ScoreCount(BaseModel):
    score: int
    count: int


class DashboardOut(BaseModel):
    run_id: int
    analysis_date: datetime.date
    total_customers: int
    risk_counts: dict[str, int]
    revenue_at_risk: float
    risk_distribution: list[RiskLevelCount]
    revenue_by_city: list[CityRevenue]
    score_histogram: list[ScoreCount]


class RunOut(BaseModel):
    run_id: int
    run_at: datetime.datetime
    analysis_date: datetime.date
    status: str
    low: int
    medium: int
    high: int
    revenue_at_risk: float


class ScoreRowOut(BaseModel):
    customer_id: int
    name: str
    city: str
    plan: str
    risk_score: int
    risk_level: str
    recency_days: float | None
    frequency_90d: int
    total_spend: float
    spend_trend: float
    frequency_trend: float
    refund_rate: float
    suggested_action: str


class PaginatedScoresOut(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[ScoreRowOut]


class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_date: datetime.date
    amount: float | None
    category: str
    status: str
    is_revenue: bool


class ScoreHistoryEntryOut(BaseModel):
    run_at: datetime.datetime
    analysis_date: datetime.date
    risk_score: int
    risk_level: str


class CustomerDetailOut(BaseModel):
    customer_id: int
    name: str
    city: str
    plan: str
    signup_date: datetime.date
    tenure_days: int
    risk_score: int | None
    risk_level: str | None
    suggested_action: str | None
    why: list[str]
    transactions: list[TransactionOut]
    score_history: list[ScoreHistoryEntryOut]
