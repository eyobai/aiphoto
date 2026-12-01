"""Templates, loaded by the apps so new ones appear without an app update.

Clients keep the highest `revision` they have seen and ask for `?since_revision=N`: they get every template
created, changed or retired since (retired ones with `active: false`, so they can drop them).
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import require_admin
from app.models import Template
from app.services import templates as svc

router = APIRouter(tags=["templates"])


class TemplateOut(BaseModel):
    slug: str
    name: dict[str, str]
    category: str
    document: dict[str, Any]
    suggested_scene: str | None
    is_premium: bool
    sort_order: int
    revision: int
    active: bool


class TemplateList(BaseModel):
    revision: int
    templates: list[TemplateOut]


def template_out(t: Template) -> TemplateOut:
    return TemplateOut(
        slug=t.slug, name=t.name, category=t.category, document=t.document, suggested_scene=t.suggested_scene,
        is_premium=t.is_premium, sort_order=t.sort_order, revision=t.revision, active=t.is_active,
    )  # fmt: skip


@router.get("/templates", response_model=TemplateList)
def list_templates(
    response: Response,
    since_revision: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> TemplateList:
    q = select(Template).where(Template.revision > since_revision)
    if since_revision == 0:
        q = q.where(Template.is_active.is_(True))
    rows = list(db.scalars(q.order_by(Template.sort_order, Template.slug)))
    latest = db.scalar(select(func.coalesce(func.max(Template.revision), 0)))
    response.headers["Cache-Control"] = "public, max-age=300"
    return TemplateList(revision=int(latest), templates=[template_out(t) for t in rows])


@router.get("/templates/{slug}", response_model=TemplateOut)
def get_template(slug: str, db: Session = Depends(get_db)) -> TemplateOut:
    t = db.scalar(select(Template).where(Template.slug == slug, Template.is_active.is_(True)))
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "template not found")
    return template_out(t)


@router.put("/admin/templates/{slug}", response_model=TemplateOut, dependencies=[Depends(require_admin)])
def put_template(slug: str, body: svc.TemplateIn, db: Session = Depends(get_db)) -> TemplateOut:
    if body.slug != slug:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "slug in the path and body differ")
    row = svc.upsert(db, body)
    db.commit()
    db.refresh(row)
    return template_out(row)


@router.delete(
    "/admin/templates/{slug}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_admin)]
)
def delete_template(slug: str, db: Session = Depends(get_db)) -> Response:
    if not svc.deactivate(db, slug):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "template not found")
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
