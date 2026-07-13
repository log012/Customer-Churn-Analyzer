"""Auth endpoints: register, login, refresh, logout, me. Kept as one thin
router (not a services/ layer) since every operation here is a direct,
small CRUD action over User/BusinessUser/RefreshToken - there's no pandas
engine or multi-step business logic to separate out the way ingestion/
analysis have.
"""
import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import settings
from app.core.dependencies import get_current_user, get_db
from app.core.rate_limit import limiter
from app.db.models import Business, BusinessUser, RefreshToken, Role, User
from app.services import audit

router = APIRouter(prefix="/auth", tags=["auth"])

MIN_PASSWORD_LENGTH = 8


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=MIN_PASSWORD_LENGTH)
    full_name: str
    business_name: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    is_active: bool
    created_at: datetime.datetime


class BusinessMembershipOut(BaseModel):
    business_id: int
    business_name: str
    role: Role


class MeOut(BaseModel):
    user: UserOut
    businesses: list[BusinessMembershipOut]


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH)


class SessionOut(BaseModel):
    id: int
    created_at: datetime.datetime
    expires_at: datetime.datetime
    is_current: bool


def _issue_tokens(response: Response, user: User, db: Session) -> None:
    """Sets both cookies and stores a hashed record of the new refresh
    token. Shared by register/login/refresh so all three issue tokens
    identically."""
    access_token = security.create_access_token(user.id)
    refresh_token = security.generate_refresh_token()
    expires_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(
        days=settings.REFRESH_TOKEN_EXPIRE_DAYS
    )

    db.add(RefreshToken(user_id=user.id, token_hash=security.hash_refresh_token(refresh_token), expires_at=expires_at))
    db.commit()

    response.set_cookie(
        security.ACCESS_TOKEN_COOKIE_NAME,
        access_token,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        **security.COOKIE_KWARGS,
    )
    response.set_cookie(
        security.REFRESH_TOKEN_COOKIE_NAME,
        refresh_token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        **security.COOKIE_KWARGS,
    )


def _clear_cookies(response: Response) -> None:
    for name in (security.ACCESS_TOKEN_COOKIE_NAME, security.REFRESH_TOKEN_COOKIE_NAME):
        response.delete_cookie(name, httponly=True, secure=settings.COOKIE_SECURE, samesite="lax")


@router.post("/register", response_model=UserOut, status_code=201)
@limiter.limit("5/minute")
def register(request: Request, payload: RegisterRequest, response: Response, db: Session = Depends(get_db)):
    existing = db.execute(select(User).where(User.email == payload.email)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    user = User(email=payload.email, password_hash=security.hash_password(payload.password), full_name=payload.full_name)
    db.add(user)
    db.flush()  # assigns user.id without committing yet

    # Every registration gets its own brand-new business - unlike
    # get_or_create_business (Stage A's single shared-business convenience),
    # real signups must never share a tenant.
    business = Business(name=payload.business_name)
    db.add(business)
    db.flush()

    db.add(BusinessUser(user_id=user.id, business_id=business.id, role=Role.owner))
    db.commit()
    db.refresh(user)

    _issue_tokens(response, user, db)
    return user


@router.post("/login", response_model=UserOut)
@limiter.limit("5/minute")
def login(request: Request, payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.email == payload.email)).scalar_one_or_none()
    if user is None or not user.is_active or not security.verify_password(payload.password, user.password_hash):
        # business_id: attributed to the matched user's oldest business (so
        # its owner can see it in Settings) if the email matched a real
        # account; None if the email doesn't match anyone at all.
        business_id = None
        if user is not None:
            membership = db.execute(
                select(BusinessUser).where(BusinessUser.user_id == user.id).order_by(BusinessUser.id.asc())
            ).scalars().first()
            business_id = membership.business_id if membership else None
        audit.log_event(
            db,
            business_id=business_id,
            user_id=user.id if user is not None else None,
            action="login_failed",
            detail=f"Failed login attempt for {payload.email}",
        )
        raise HTTPException(status_code=401, detail="Incorrect email or password")

    _issue_tokens(response, user, db)
    return user


@router.post("/refresh", response_model=UserOut)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    raw_token = request.cookies.get(security.REFRESH_TOKEN_COOKIE_NAME)
    if not raw_token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    token_hash = security.hash_refresh_token(raw_token)
    token_row = db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash)).scalar_one_or_none()
    if token_row is None:
        raise HTTPException(status_code=401, detail="Invalid session, please log in again")

    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

    if token_row.revoked_at is not None:
        # This exact token was already used once before (rotation already
        # happened) - reuse means either the legitimate client retried after
        # missing the response, or the token was stolen. Treat it as
        # possible theft: kill every refresh token this user has, forcing a
        # fresh login everywhere rather than silently trusting it.
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == token_row.user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        db.commit()
        raise HTTPException(status_code=401, detail="Session invalidated, please log in again")

    if token_row.expires_at < now:
        raise HTTPException(status_code=401, detail="Session expired, please log in again")

    user = db.get(User, token_row.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid session, please log in again")

    token_row.revoked_at = now
    db.commit()

    _issue_tokens(response, user, db)
    return user


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    raw_token = request.cookies.get(security.REFRESH_TOKEN_COOKIE_NAME)
    if raw_token:
        token_hash = security.hash_refresh_token(raw_token)
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == token_hash, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None))
        )
        db.commit()

    _clear_cookies(response)
    return {"detail": "Logged out"}


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    memberships = db.execute(select(BusinessUser).where(BusinessUser.user_id == user.id)).scalars().all()
    businesses = [
        BusinessMembershipOut(business_id=m.business_id, business_name=m.business.name, role=m.role)
        for m in memberships
    ]
    return MeOut(user=UserOut.model_validate(user), businesses=businesses)


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not security.verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=401, detail="Your current password is incorrect")

    user.password_hash = security.hash_password(payload.new_password)

    # Same paranoid-on-compromise pattern as the refresh-reuse-detection
    # branch above: a password change is exactly the moment to force every
    # session (including this one) to log in again, not just this device.
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    db.execute(
        update(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)).values(revoked_at=now)
    )
    db.commit()

    _clear_cookies(response)
    return {"detail": "Password changed. Please log in again."}


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    tokens = db.execute(
        select(RefreshToken).where(
            RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None), RefreshToken.expires_at > now
        )
    ).scalars().all()

    raw_token = request.cookies.get(security.REFRESH_TOKEN_COOKIE_NAME)
    current_hash = security.hash_refresh_token(raw_token) if raw_token else None

    return [
        SessionOut(
            id=token.id,
            created_at=token.created_at,
            expires_at=token.expires_at,
            is_current=token.token_hash == current_hash,
        )
        for token in tokens
    ]


@router.delete("/sessions/{session_id}")
def revoke_session(session_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    token = db.get(RefreshToken, session_id)
    if token is None or token.user_id != user.id:
        raise HTTPException(status_code=404, detail="Session not found")

    if token.revoked_at is None:
        token.revoked_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        db.commit()

    return {"detail": "Session revoked."}
