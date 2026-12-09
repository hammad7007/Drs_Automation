"""Doctor profile (the onboarding wizard saves through this), branding and uploads."""
import io
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import storage
from app.auth import Principal, tenant_user
from app.config import settings
from app.db import audit, session_scope
from app.models import DoctorBranding, DoctorProfile, KnowledgeDocument, Specialty

router = APIRouter(prefix="/api/v1", tags=["onboarding"])

POST_FORMATS = ["single_image"]
PLATFORMS = ["facebook", "instagram", "whatsapp", "linkedin", "website"]
# Fonts must be bundled with the image renderer (Phase 3), so the list is fixed here.
FONTS = ["Inter", "Poppins", "Merriweather", "Noto Sans", "Noto Naskh Arabic", "Noto Nastaliq Urdu"]
DOC_KINDS = Literal["previous_post", "medical_document", "educational_material", "branding_guideline"]
IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp"}
DOC_TYPES = IMAGE_TYPES | {
    "application/pdf",
    "text/plain",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
MAX_DOCUMENTS = 50  # per doctor. ponytail: move to plan limits if anyone hits it.


class ProfileIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)
    qualifications: str | None = Field(default=None, max_length=300)
    bio: str | None = Field(default=None, max_length=2000)
    specialty_code: str | None = Field(default=None, max_length=50)
    clinic_name: str | None = Field(default=None, max_length=200)
    contact_phone: str | None = Field(default=None, max_length=30)
    contact_email: EmailStr | None = None
    target_audience: str | None = Field(default=None, max_length=500)
    languages: list[str] = Field(default=["en"], min_length=1, max_length=5)
    tone: str | None = Field(default=None, max_length=100)
    posts_per_week: int = Field(default=3, ge=1, le=7)
    post_formats: list[str] = Field(default=["single_image"], min_length=1)
    platforms: list[str] = []
    content_preferences: str | None = Field(default=None, max_length=2000)
    topics_to_avoid: str | None = Field(default=None, max_length=2000)
    disclaimer: str | None = Field(default=None, max_length=1000)
    auto_suggest_paused: bool = False
    onboarding_completed: bool = False

    @field_validator("languages")
    @classmethod
    def _languages(cls, value: list[str]) -> list[str]:
        return _subset(value, settings.languages, "languages")

    @field_validator("post_formats")
    @classmethod
    def _formats(cls, value: list[str]) -> list[str]:
        return _subset(value, POST_FORMATS, "post_formats")

    @field_validator("platforms")
    @classmethod
    def _platforms(cls, value: list[str]) -> list[str]:
        return _subset(value, PLATFORMS, "platforms")


class BrandingIn(BaseModel):
    primary_color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    secondary_color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    accent_color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    heading_font: str
    body_font: str

    @field_validator("heading_font", "body_font")
    @classmethod
    def _font(cls, value: str) -> str:
        if value not in FONTS:
            raise ValueError(f"font must be one of {FONTS}")
        return value


def _subset(value: list[str], allowed: list[str], name: str) -> list[str]:
    unknown = set(value) - set(allowed)
    if unknown:
        raise ValueError(f"unknown {name}: {sorted(unknown)}")
    return list(dict.fromkeys(value))


def get_doctor(s: Session, principal: Principal) -> DoctorProfile:
    """The caller's doctor profile; everything else in the product hangs off it."""
    doctor = s.scalar(select(DoctorProfile).where(DoctorProfile.user_id == principal.user_id))
    if doctor is None:
        raise HTTPException(409, "Create your profile first")
    return doctor


def sniff(data: bytes) -> tuple[str, str] | None:
    """File type from content, never from the client's filename or header."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    if data.startswith(b"%PDF-"):
        return "application/pdf", "pdf"
    if data.startswith(b"PK\x03\x04"):
        try:
            if "word/document.xml" in zipfile.ZipFile(io.BytesIO(data)).namelist():
                return "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"
        except zipfile.BadZipFile:
            pass
        return None
    if data and b"\x00" not in data:
        try:
            data.decode("utf-8")
            return "text/plain", "txt"
        except UnicodeDecodeError:
            pass
    return None


def _read_upload(file: UploadFile, allowed: set[str]) -> tuple[bytes, str, str]:
    # ponytail: the whole body is already spooled to disk by now; cap request size at the proxy (Phase 6).
    limit = settings.max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File is larger than {settings.max_upload_mb} MB")
    kind = sniff(data)
    if kind is None or kind[0] not in allowed:
        raise HTTPException(415, "Unsupported file type")
    return data, kind[0], kind[1]


def _profile_out(profile: DoctorProfile, specialty_code: str | None) -> dict:
    fields = ProfileIn.model_fields.keys() - {"specialty_code", "onboarding_completed"}
    return {
        "id": profile.id,
        **{name: getattr(profile, name) for name in fields},
        "specialty_code": specialty_code,
        "onboarding_completed": profile.onboarding_completed_at is not None,
    }


@router.get("/options")
def options(principal: Principal = Depends(tenant_user)) -> dict:
    """Choices for the onboarding and settings forms."""
    with session_scope(principal.tenant_id) as s:
        specialties = s.execute(select(Specialty.code, Specialty.name).order_by(Specialty.name)).all()
    return {
        "specialties": [{"code": code, "name": name} for code, name in specialties],
        "languages": settings.languages,
        "post_formats": POST_FORMATS,
        "platforms": PLATFORMS,
        "fonts": FONTS,
    }


@router.get("/profile")
def get_profile(principal: Principal = Depends(tenant_user)) -> dict:
    with session_scope(principal.tenant_id) as s:
        row = s.execute(
            select(DoctorProfile, Specialty.code)
            .outerjoin(Specialty, Specialty.id == DoctorProfile.specialty_id)
            .where(DoctorProfile.user_id == principal.user_id)
        ).first()
    if not row:
        raise HTTPException(404, "Profile not created yet")
    return _profile_out(row[0], row[1])


@router.put("/profile")
def put_profile(body: ProfileIn, principal: Principal = Depends(tenant_user)) -> dict:
    with session_scope(principal.tenant_id) as s:
        specialty_id = None
        if body.specialty_code:
            specialty_id = s.scalar(select(Specialty.id).where(Specialty.code == body.specialty_code))
            if specialty_id is None:
                raise HTTPException(422, "Unknown specialty_code")
        profile = s.scalar(select(DoctorProfile).where(DoctorProfile.user_id == principal.user_id))
        created = profile is None
        if created:
            profile = DoctorProfile(tenant_id=principal.tenant_id, user_id=principal.user_id)
            s.add(profile)
        for name, value in body.model_dump(exclude={"specialty_code", "onboarding_completed"}).items():
            setattr(profile, name, value)
        profile.specialty_id = specialty_id
        if body.onboarding_completed and profile.onboarding_completed_at is None:
            profile.onboarding_completed_at = datetime.now(timezone.utc)
        s.flush()
        if created:
            s.add(DoctorBranding(tenant_id=principal.tenant_id, doctor_id=profile.id))
        audit(s, "profile.updated", tenant_id=principal.tenant_id, user_id=principal.user_id)
        return _profile_out(profile, body.specialty_code)


def _branding_out(branding: DoctorBranding) -> dict:
    return {
        "primary_color": branding.primary_color,
        "secondary_color": branding.secondary_color,
        "accent_color": branding.accent_color,
        "heading_font": branding.heading_font,
        "body_font": branding.body_font,
        "logo_url": storage.url(branding.logo_key) if branding.logo_key else None,
        "photo_url": storage.url(branding.photo_key) if branding.photo_key else None,
    }


def _branding(s: Session, principal: Principal) -> DoctorBranding:
    doctor = get_doctor(s, principal)
    return s.scalars(select(DoctorBranding).where(DoctorBranding.doctor_id == doctor.id)).one()


@router.get("/branding")
def get_branding(principal: Principal = Depends(tenant_user)) -> dict:
    with session_scope(principal.tenant_id) as s:
        return _branding_out(_branding(s, principal))


@router.put("/branding")
def put_branding(body: BrandingIn, principal: Principal = Depends(tenant_user)) -> dict:
    with session_scope(principal.tenant_id) as s:
        branding = _branding(s, principal)
        for name, value in body.model_dump().items():
            setattr(branding, name, value)
        audit(s, "branding.updated", tenant_id=principal.tenant_id, user_id=principal.user_id)
        return _branding_out(branding)


@router.post("/branding/logo")
def upload_logo(file: UploadFile, principal: Principal = Depends(tenant_user)) -> dict:
    data, content_type, ext = _read_upload(file, IMAGE_TYPES)
    key = f"{principal.tenant_id}/logo/{uuid.uuid4()}.{ext}"
    with session_scope(principal.tenant_id) as s:
        branding = _branding(s, principal)
        storage.put(key, data, content_type)
        old_key, branding.logo_key = branding.logo_key, key
        audit(s, "branding.logo_uploaded", tenant_id=principal.tenant_id, user_id=principal.user_id)
        result = _branding_out(branding)
    if old_key:
        storage.delete(old_key)
    return result


@router.post("/branding/photo")
def upload_photo(file: UploadFile, principal: Principal = Depends(tenant_user)) -> dict:
    """Doctor portrait photo featured on the top-left of generated infographic posts."""
    data, content_type, ext = _read_upload(file, IMAGE_TYPES)
    key = f"{principal.tenant_id}/photo/{uuid.uuid4()}.{ext}"
    with session_scope(principal.tenant_id) as s:
        branding = _branding(s, principal)
        storage.put(key, data, content_type)
        old_key, branding.photo_key = branding.photo_key, key
        audit(s, "branding.photo_uploaded", tenant_id=principal.tenant_id, user_id=principal.user_id)
        result = _branding_out(branding)
    if old_key:
        storage.delete(old_key)
    return result


def _document_out(doc: KnowledgeDocument) -> dict:
    return {
        "id": doc.id,
        "kind": doc.kind,
        "filename": doc.filename,
        "content_type": doc.content_type,
        "size_bytes": doc.size_bytes,
        "created_at": doc.created_at,
        "url": storage.url(doc.storage_key),
    }


@router.get("/knowledge")
def list_documents(principal: Principal = Depends(tenant_user)) -> list[dict]:
    with session_scope(principal.tenant_id) as s:
        docs = s.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.created_at.desc())).all()
        return [_document_out(d) for d in docs]


@router.post("/knowledge", status_code=201)
def upload_document(
    file: UploadFile, kind: DOC_KINDS = Form(), principal: Principal = Depends(tenant_user)
) -> dict:
    data, content_type, ext = _read_upload(file, DOC_TYPES)
    filename = Path(file.filename or f"upload.{ext}").name[:200].replace('"', "")
    key = f"{principal.tenant_id}/knowledge/{uuid.uuid4()}.{ext}"
    with session_scope(principal.tenant_id) as s:
        doctor = get_doctor(s, principal)
        count = s.scalar(select(func.count()).select_from(KnowledgeDocument))
        if count >= MAX_DOCUMENTS:
            raise HTTPException(409, f"Document limit reached ({MAX_DOCUMENTS})")
        storage.put(key, data, content_type, download_name=filename)
        doc = KnowledgeDocument(
            tenant_id=principal.tenant_id,
            doctor_id=doctor.id,
            kind=kind,
            filename=filename,
            content_type=content_type,
            size_bytes=len(data),
            storage_key=key,
        )
        s.add(doc)
        audit(s, "knowledge.uploaded", tenant_id=principal.tenant_id, user_id=principal.user_id)
        s.flush()
        return _document_out(doc)


@router.delete("/knowledge/{document_id}", status_code=204)
def delete_document(document_id: uuid.UUID, principal: Principal = Depends(tenant_user)) -> None:
    with session_scope(principal.tenant_id) as s:
        doc = s.get(KnowledgeDocument, document_id)  # row-level security hides other tenants' rows
        if doc is None:
            raise HTTPException(404, "Document not found")
        key = doc.storage_key
        s.delete(doc)
        audit(s, "knowledge.deleted", tenant_id=principal.tenant_id, user_id=principal.user_id)
    storage.delete(key)
