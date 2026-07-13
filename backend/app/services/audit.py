"""Structured audit logging: who uploaded, who ran analysis, who invited
whom, login failures. Deliberately a small, separate commit called from the
API layer right after each real action succeeds/fails, rather than
threading this through already-tested service internals.
"""
from app.db.models import AuditLog


def log_event(session, business_id, user_id, action, detail):
    session.add(AuditLog(business_id=business_id, user_id=user_id, action=action, detail=detail))
    session.commit()
