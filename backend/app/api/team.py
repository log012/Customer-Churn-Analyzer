"""Team management: list/invite/change-role/remove members of the current
business. Business-scoped (unlike auth.py's change-password/sessions, which
act on the caller's own identity with no business context) - every mutating
endpoint here is owner-only, per CLAUDE.md's role model (owner: everything
including inviting/removing members; analyst: upload + run analysis only).
"""
import secrets

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.schemas import AuditLogEntryOut, ChangeRoleRequest, InviteMemberOut, InviteMemberRequest, TeamMemberOut
from app.core import security
from app.core.dependencies import get_current_business, get_current_user, get_db, require_role
from app.db.models import AuditLog, BusinessUser, Role, User
from app.services import audit

router = APIRouter(prefix="/api/team", tags=["team"])


def _member_out(membership: BusinessUser) -> TeamMemberOut:
    return TeamMemberOut(
        business_user_id=membership.id,
        email=membership.user.email,
        full_name=membership.user.full_name,
        role=membership.role,
    )


def _owner_count(db: Session, business_id: int) -> int:
    return db.execute(
        select(func.count())
        .select_from(BusinessUser)
        .where(BusinessUser.business_id == business_id, BusinessUser.role == Role.owner)
    ).scalar()


def _get_owned_membership(db: Session, business_user_id: int, business_id: int) -> BusinessUser:
    membership = db.get(BusinessUser, business_user_id)
    if membership is None or membership.business_id != business_id:
        raise HTTPException(status_code=404, detail="Team member not found")
    return membership


@router.get("/members", response_model=list[TeamMemberOut])
def list_members(business_and_role=Depends(get_current_business), db: Session = Depends(get_db)):
    business, _role = business_and_role
    memberships = db.execute(select(BusinessUser).where(BusinessUser.business_id == business.id)).scalars().all()
    return [_member_out(m) for m in memberships]


@router.post("/invite", response_model=InviteMemberOut, status_code=201)
def invite_member(
    payload: InviteMemberRequest,
    business_and_role=Depends(require_role(Role.owner)),
    inviter: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    business, _role = business_and_role
    user = db.execute(select(User).where(User.email == payload.email)).scalar_one_or_none()
    temporary_password = None

    if user is None:
        temporary_password = secrets.token_urlsafe(12)
        user = User(
            email=payload.email,
            password_hash=security.hash_password(temporary_password),
            full_name=payload.full_name,
        )
        db.add(user)
        db.flush()
    else:
        existing_membership = db.execute(
            select(BusinessUser).where(BusinessUser.user_id == user.id, BusinessUser.business_id == business.id)
        ).scalar_one_or_none()
        if existing_membership is not None:
            raise HTTPException(status_code=409, detail="This person is already on your team.")

    membership = BusinessUser(user_id=user.id, business_id=business.id, role=payload.role)
    db.add(membership)
    db.commit()
    db.refresh(membership)

    audit.log_event(
        db, business_id=business.id, user_id=inviter.id, action="invite_member",
        detail=f"Invited {payload.email} as {payload.role.value}",
    )

    return InviteMemberOut(business_user_id=membership.id, email=user.email, temporary_password=temporary_password)


@router.patch("/members/{business_user_id}", response_model=TeamMemberOut)
def change_member_role(
    business_user_id: int,
    payload: ChangeRoleRequest,
    business_and_role=Depends(require_role(Role.owner)),
    db: Session = Depends(get_db),
):
    business, _role = business_and_role
    membership = _get_owned_membership(db, business_user_id, business.id)

    if membership.role == Role.owner and payload.role != Role.owner and _owner_count(db, business.id) <= 1:
        raise HTTPException(status_code=400, detail="A business must have at least one owner.")

    membership.role = payload.role
    db.commit()
    db.refresh(membership)
    return _member_out(membership)


@router.delete("/members/{business_user_id}")
def remove_member(
    business_user_id: int,
    business_and_role=Depends(require_role(Role.owner)),
    db: Session = Depends(get_db),
):
    business, _role = business_and_role
    membership = _get_owned_membership(db, business_user_id, business.id)

    if membership.role == Role.owner and _owner_count(db, business.id) <= 1:
        raise HTTPException(status_code=400, detail="A business must have at least one owner.")

    db.delete(membership)
    db.commit()
    return {"detail": "Removed from the team."}


@router.get("/audit-log", response_model=list[AuditLogEntryOut])
def audit_log(business_and_role=Depends(require_role(Role.owner)), db: Session = Depends(get_db)):
    business, _role = business_and_role
    entries = db.execute(
        select(AuditLog)
        .where(AuditLog.business_id == business.id)
        .order_by(AuditLog.created_at.desc())
        .limit(50)
    ).scalars().all()
    return [
        AuditLogEntryOut(
            id=e.id, action=e.action, detail=e.detail, user_email=e.user.email if e.user else None,
            created_at=e.created_at,
        )
        for e in entries
    ]
