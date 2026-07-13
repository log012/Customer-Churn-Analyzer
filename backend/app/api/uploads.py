"""The 3-step column-mapper flow: guess -> confirm -> ingest. See
app.services.uploads for the actual matching/validation/ingestion logic -
this router just handles the HTTP shape and tenant scoping.
"""
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.api.schemas import ConfirmMappingOut, ConfirmMappingRequest, IngestResultOut, UploadOut
from app.core.dependencies import get_current_user, get_db, require_role
from app.db.models import FileKind, Role, Upload, User
from app.engine.errors import PipelineInputError
from app.services import audit
from app.services import uploads as upload_service

router = APIRouter(prefix="/api/uploads", tags=["uploads"])


def _get_owned_upload(db, upload_id, business_id):
    upload = db.get(Upload, upload_id)
    if upload is None or upload.business_id != business_id:
        raise HTTPException(status_code=404, detail="Upload not found")
    return upload


@router.post("", response_model=UploadOut, status_code=201)
async def create_upload(
    file: UploadFile = File(...),
    file_kind: FileKind = Form(...),
    business_and_role=Depends(require_role(Role.owner, Role.analyst)),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    business, _role = business_and_role
    raw_content = await file.read()

    try:
        upload, applied_template = upload_service.create_upload(
            db, business.id, file_kind, file.filename, raw_content
        )
    except PipelineInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    audit.log_event(
        db, business_id=business.id, user_id=user.id, action="upload",
        detail=f"Uploaded '{file.filename}' ({file_kind.value})",
    )

    headers, sample_rows = upload_service.get_preview(upload)
    return UploadOut(
        upload_id=upload.id,
        file_kind=upload.file_kind.value,
        headers=headers,
        sample_rows=sample_rows,
        header_row_index=upload.header_row_index,
        guessed_mapping=upload.guessed_mapping,
        applied_saved_template=applied_template,
    )


@router.post("/{upload_id}/mapping", response_model=ConfirmMappingOut)
def confirm_mapping(
    upload_id: int,
    payload: ConfirmMappingRequest,
    business_and_role=Depends(require_role(Role.owner, Role.analyst)),
    db: Session = Depends(get_db),
):
    business, _role = business_and_role
    upload = _get_owned_upload(db, upload_id, business.id)

    results, is_valid = upload_service.confirm_mapping(db, upload, payload.mapping)
    return ConfirmMappingOut(upload_id=upload.id, is_valid=is_valid, results=results)


@router.post("/{upload_id}/ingest", response_model=IngestResultOut)
def ingest(
    upload_id: int,
    business_and_role=Depends(require_role(Role.owner, Role.analyst)),
    db: Session = Depends(get_db),
):
    business, _role = business_and_role
    upload = _get_owned_upload(db, upload_id, business.id)

    if upload.status != "mapped":
        raise HTTPException(status_code=400, detail="Confirm this upload's column mapping before ingesting it.")

    try:
        summary = upload_service.ingest_pair(db, business.id, upload)
    except PipelineInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return IngestResultOut(**summary)
