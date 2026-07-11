"""FastAPI dependencies: DB session, current user, and current business.

get_current_business is THE place tenancy gets enforced (CLAUDE.md's
non-negotiable rule 3) - every future endpoint that touches business data
depends on it (directly or via require_role) instead of trusting a
business_id the client sends.
"""
import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import security
from app.db.models import Business, BusinessUser, Role, User
from app.db.session import get_engine, get_session_factory

# One engine/session-factory for the life of the process - not per-request -
# mirroring how streamlit_demo caches its engine, just via a module-level
# singleton instead of st.cache_resource.
_engine = get_engine()
_SessionLocal = get_session_factory(_engine)


def get_db():
    db = _SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(security.ACCESS_TOKEN_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    try:
        payload = security.decode_access_token(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired, please log in again")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid authentication")

    user = db.get(User, int(payload["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid authentication")
    return user


def get_current_business(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> tuple[Business, Role]:
    """Resolves which business this request acts on. An X-Business-Id header
    is only ever honored if a business_users row proves this user actually
    belongs to that business - never trusted at face value. With no header,
    defaults to the user's oldest membership (a real "switch active
    business" UI is a frontend concern for later)."""
    query = select(BusinessUser).where(BusinessUser.user_id == user.id)

    header_business_id = request.headers.get("X-Business-Id")
    if header_business_id is not None:
        try:
            header_business_id = int(header_business_id)
        except ValueError:
            raise HTTPException(status_code=403, detail="You don't have access to this business")
        query = query.where(BusinessUser.business_id == header_business_id)
    else:
        query = query.order_by(BusinessUser.id.asc())

    membership = db.execute(query).scalars().first()
    if membership is None:
        raise HTTPException(status_code=403, detail="You don't have access to this business")
    return membership.business, membership.role


def require_role(*allowed_roles: Role):
    """Dependency factory: `Depends(require_role(Role.owner))` etc. Endpoints
    that don't care about role can just depend on get_current_business
    directly."""

    def _check_role(business_and_role: tuple[Business, Role] = Depends(get_current_business)) -> tuple[Business, Role]:
        _, role = business_and_role
        if role not in allowed_roles:
            raise HTTPException(status_code=403, detail="You don't have permission to do this")
        return business_and_role

    return _check_role
