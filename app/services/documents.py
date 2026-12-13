from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.exceptions import NotFoundError
from app.models import Document
from app.schemas import DocumentCreate, DocumentUpdate
from app.services.audit_logs import append_business_log, commit_business_transaction


def create_document(db: Session, payload: DocumentCreate, audit: AuditContext) -> Document:
    document = Document(**payload.model_dump())
    db.add(document)
    db.flush()
    append_business_log(
        db,
        context=audit,
        action="document.create",
        resource_type="document",
        resource_id=document.id,
        old_values=None,
        new_values={"title": document.title},
    )
    commit_business_transaction(db, context=audit)
    db.refresh(document)
    return document


def list_documents(db: Session) -> list[Document]:
    return list(db.scalars(select(Document).order_by(Document.created_at.desc())).all())


def get_document(db: Session, document_id: UUID) -> Document:
    document = db.get(Document, document_id)
    if document is None:
        raise NotFoundError("Document")
    return document


def update_document(
    db: Session, document_id: UUID, payload: DocumentUpdate, audit: AuditContext
) -> Document:
    document = get_document(db, document_id)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        from app.exceptions import BadRequestError

        raise BadRequestError("At least one field must be provided.")
    old_values = {"title": document.title}
    for field, value in changes.items():
        setattr(document, field, value)
    append_business_log(
        db,
        context=audit,
        action="document.update",
        resource_type="document",
        resource_id=document.id,
        old_values=old_values,
        new_values={"title": document.title},
    )
    commit_business_transaction(db, context=audit)
    db.refresh(document)
    return document


def delete_document(db: Session, document_id: UUID, audit: AuditContext) -> None:
    document = get_document(db, document_id)
    db.delete(document)
    append_business_log(
        db,
        context=audit,
        action="document.delete",
        resource_type="document",
        resource_id=document.id,
        old_values={"title": document.title},
        new_values=None,
    )
    commit_business_transaction(db, context=audit)
