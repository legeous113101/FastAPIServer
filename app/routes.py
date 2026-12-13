from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.database import get_db
from app.dependencies import get_audit_context, require_permission
from app.models import Document
from app.schemas import DocumentCreate, DocumentResponse, DocumentUpdate
from app.services import documents

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission("document:create"))],
)
def create_document(
    payload: DocumentCreate,
    db: Session = Depends(get_db),
    audit: AuditContext = Depends(get_audit_context),
) -> Document:
    return documents.create_document(db, payload, audit)


@router.get(
    "",
    response_model=list[DocumentResponse],
    dependencies=[Depends(require_permission("document:read"))],
)
def list_documents(db: Session = Depends(get_db)) -> list[Document]:
    return documents.list_documents(db)


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
    dependencies=[Depends(require_permission("document:read"))],
)
def get_document(document_id: UUID, db: Session = Depends(get_db)) -> Document:
    return documents.get_document(db, document_id)


@router.patch(
    "/{document_id}",
    response_model=DocumentResponse,
    dependencies=[Depends(require_permission("document:update"))],
)
def update_document(
    document_id: UUID,
    payload: DocumentUpdate,
    db: Session = Depends(get_db),
    audit: AuditContext = Depends(get_audit_context),
) -> Document:
    return documents.update_document(db, document_id, payload, audit)


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_permission("document:delete"))],
)
def delete_document(
    document_id: UUID,
    db: Session = Depends(get_db),
    audit: AuditContext = Depends(get_audit_context),
) -> Response:
    documents.delete_document(db, document_id, audit)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
