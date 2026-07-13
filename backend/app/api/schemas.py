"""Pydantic response models for the business-data and upload endpoints
(api/business.py, api/uploads.py). Auth's own request/response models stay
in api/auth.py - these are unrelated to login/session concerns.
"""
import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr

from app.db.models import Role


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


class MappingFieldGuess(BaseModel):
    source_column: str | None
    confidence: str | None  # high | medium | low | None


class UploadOut(BaseModel):
    upload_id: int
    file_kind: str
    headers: list[str]
    sample_rows: list[dict[str, Any]]
    header_row_index: int
    guessed_mapping: dict[str, MappingFieldGuess]
    applied_saved_template: bool


class ConfirmMappingRequest(BaseModel):
    mapping: dict[str, str | None]


class MappingFieldResult(BaseModel):
    status: str  # ok | warning | error
    message: str


class ConfirmMappingOut(BaseModel):
    upload_id: int
    is_valid: bool
    results: dict[str, MappingFieldResult]


class IngestResultOut(BaseModel):
    customers_in: int
    customers_out: int
    transactions_in: int
    transactions_out: int
    duplicate_transaction_rows: int
    duplicate_customer_ids: int
    orphan_transactions: int
    missing_amount: int
    negative_completed_amount: int
    cleaning_log: list[str]
    mapping_warnings: list[str]


class TeamMemberOut(BaseModel):
    business_user_id: int
    email: str
    full_name: str
    role: Role


class InviteMemberRequest(BaseModel):
    email: EmailStr
    full_name: str
    role: Role


class InviteMemberOut(BaseModel):
    business_user_id: int
    email: str
    temporary_password: str | None


class ChangeRoleRequest(BaseModel):
    role: Role


class AuditLogEntryOut(BaseModel):
    id: int
    action: str
    detail: str
    user_email: str | None
    created_at: datetime.datetime
