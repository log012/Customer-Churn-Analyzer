"""SQLAlchemy 2.0 ORM models for the web app's database layer.

Every table carries a business_id so the schema is multi-tenant from day
one, even though today there is only ever one business. src/ never imports
from here - this module is the only place that knows about SQL.
"""
import datetime
import enum

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    JSON,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utcnow():
    """datetime.utcnow() is deprecated; this is its non-deprecated
    equivalent - naive UTC, matching how SQLite stores these columns."""
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Business(Base):
    __tablename__ = "businesses"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=_utcnow)

    customers: Mapped[list["Customer"]] = relationship(back_populates="business", cascade="all, delete-orphan")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="business", cascade="all, delete-orphan")
    analysis_runs: Mapped[list["AnalysisRun"]] = relationship(back_populates="business", cascade="all, delete-orphan")
    business_users: Mapped[list["BusinessUser"]] = relationship(back_populates="business", cascade="all, delete-orphan")


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (
        # Re-uploading the same customers.csv must update, not duplicate, a
        # customer - this constraint is what makes upsert-by-source-id work.
        UniqueConstraint("business_id", "source_customer_id", name="uq_customer_business_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    source_customer_id: Mapped[str] = mapped_column(String(50))  # the raw CSV's "C0184"-style id
    name: Mapped[str] = mapped_column(String(200))
    city: Mapped[str] = mapped_column(String(100))
    plan: Mapped[str] = mapped_column(String(50))
    signup_date: Mapped[datetime.date] = mapped_column(Date)
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)

    business: Mapped["Business"] = relationship(back_populates="customers")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="customer", cascade="all, delete-orphan")
    risk_scores: Mapped[list["RiskScore"]] = relationship(back_populates="customer", cascade="all, delete-orphan")


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("business_id", "source_transaction_id", name="uq_transaction_business_source"),
        Index("ix_transaction_business_customer", "business_id", "customer_id"),
        Index("ix_transaction_order_date", "order_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"))
    source_transaction_id: Mapped[str] = mapped_column(String(50))  # the raw CSV's "T000156"-style id
    order_date: Mapped[datetime.date] = mapped_column(Date)
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    category: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20))
    # True only for completed orders with a real, non-negative amount - the
    # one column downstream dashboards/queries can trust for revenue math
    # without re-deriving the rule every time.
    is_revenue: Mapped[bool] = mapped_column(default=False)

    business: Mapped["Business"] = relationship(back_populates="transactions")
    customer: Mapped["Customer"] = relationship(back_populates="transactions")


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    run_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=_utcnow)
    analysis_date: Mapped[datetime.date] = mapped_column(Date)
    engine_version: Mapped[str] = mapped_column(String(20))
    customers_count: Mapped[int] = mapped_column(default=0)
    transactions_count: Mapped[int] = mapped_column(default=0)
    cleaning_log: Mapped[str] = mapped_column(Text, default="[]")  # JSON-encoded list[str]
    status: Mapped[str] = mapped_column(String(20), default="running")  # running | complete | failed
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    business: Mapped["Business"] = relationship(back_populates="analysis_runs")
    risk_scores: Mapped[list["RiskScore"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class RiskScore(Base):
    """A snapshot, not a pointer: values here are frozen at run_at, so a run
    from three months ago still shows what was true then even if the
    underlying transactions have since changed. See db/models.py docstring
    for why tenure_days is deliberately NOT stored here."""

    __tablename__ = "risk_scores"
    __table_args__ = (
        UniqueConstraint("run_id", "customer_id", name="uq_risk_score_run_customer"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    risk_score: Mapped[int]
    risk_level: Mapped[str] = mapped_column(String(10))
    recency_days: Mapped[float | None] = mapped_column(Float, nullable=True)
    frequency_90d: Mapped[int]
    total_spend: Mapped[float]
    spend_trend: Mapped[float]
    frequency_trend: Mapped[float]
    refund_rate: Mapped[float]
    suggested_action: Mapped[str] = mapped_column(String(100))

    run: Mapped["AnalysisRun"] = relationship(back_populates="risk_scores")
    customer: Mapped["Customer"] = relationship(back_populates="risk_scores")


class Role(str, enum.Enum):
    """owner: everything, including inviting/removing members. analyst:
    upload + run analysis. viewer: read-only. Subclassing str means a Role
    compares equal to its plain string value, so `role == "owner"` and
    JSON-serializing it both just work."""

    owner = "owner"
    analyst = "analyst"
    viewer = "viewer"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=_utcnow)

    business_memberships: Mapped[list["BusinessUser"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class BusinessUser(Base):
    """Join table between users and businesses: one user can belong to
    several businesses (and vice versa), each with its own role - this is
    what get_current_business/require_role check against for every request,
    never a business_id trusted directly from the client."""

    __tablename__ = "business_users"
    __table_args__ = (UniqueConstraint("user_id", "business_id", name="uq_business_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    role: Mapped[Role] = mapped_column(Enum(Role, name="business_role"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=_utcnow)

    user: Mapped["User"] = relationship(back_populates="business_memberships")
    business: Mapped["Business"] = relationship(back_populates="business_users")


class RefreshToken(Base):
    """Only a hash of the actual refresh token is ever stored - see the
    Phase 2 plan for why. revoked_at is set both on normal rotation (the old
    token stops working the moment a new one is issued) and on logout."""

    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=_utcnow)

    user: Mapped["User"] = relationship(back_populates="refresh_tokens")


class FileKind(str, enum.Enum):
    customers = "customers"
    transactions = "transactions"


class Upload(Base):
    """One row per uploaded file, tracking it through guess -> confirm ->
    ingest. raw_content is stored in the DB (not a local temp directory) so
    the multi-step flow survives a restart and needs no shared filesystem -
    these are small CSVs, not an object-storage-scale problem."""

    __tablename__ = "uploads"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    file_kind: Mapped[FileKind] = mapped_column(Enum(FileKind, name="upload_file_kind"))
    original_filename: Mapped[str] = mapped_column(String(255))
    raw_content: Mapped[bytes] = mapped_column(LargeBinary)
    header_row_index: Mapped[int] = mapped_column(default=0)
    guessed_mapping: Mapped[dict] = mapped_column(JSON)
    confirmed_mapping: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    validation_results: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="uploaded")  # uploaded|mapped|ingested|failed
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=_utcnow)

    business: Mapped["Business"] = relationship()


class ColumnMapping(Base):
    """A saved, reusable mapping template per business+file_kind+header
    shape - so re-uploading the same billing software's export next month
    auto-applies the mapping the user already confirmed once."""

    __tablename__ = "column_mappings"
    __table_args__ = (
        UniqueConstraint("business_id", "file_kind", "header_signature", name="uq_column_mapping"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    file_kind: Mapped[FileKind] = mapped_column(Enum(FileKind, name="upload_file_kind"))
    header_signature: Mapped[str] = mapped_column(String(64))  # sha256 of the normalized header list
    mapping: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=_utcnow)

    business: Mapped["Business"] = relationship()


class AuditLog(Base):
    """Who uploaded, who ran analysis, who invited whom, login failures -
    a simple append-only trail, visible to owners in Settings.
    business_id is nullable: a login failure for an email that matches no
    user has no business to attach to. user_id is ondelete SET NULL (not
    CASCADE) so the trail survives even if the user row it names is ever
    removed."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int | None] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(50))
    detail: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=_utcnow, index=True)

    business: Mapped["Business"] = relationship()
    user: Mapped["User"] = relationship()
