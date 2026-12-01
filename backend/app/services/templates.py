"""Templates: stored as Document JSON, filled in with the seller's brand kit and product at use time.

`resolve()` is mirrored in web/src/editor/template.ts; keep the two in step (the seed tests cover both rules).
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Template
from app.models.templates import template_revision_seq
from app.services.document import (
    Document,
    ImageRef,
    LinearBackground,
    LogoLayer,
    ProductLayer,
    RadialBackground,
    SolidBackground,
    TextLayer,
)

SEED_DIR = Path(__file__).resolve().parents[2] / "templates" / "seed"
CATEGORIES = ("new", "sale", "price", "holiday")
TOKEN = re.compile(r"\{\{(shop_name|telegram|phone|price)\}\}")
FALLBACK_COLORS = {"primary": "#0E7C5A", "secondary": "#F7B801"}


class TemplateIn(BaseModel):
    """A template as written in a seed file or sent to the admin API."""

    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")
    name: dict[str, str]
    category: str
    document: Document
    suggested_scene: str | None = None
    is_premium: bool = False
    sort_order: int = 0

    @field_validator("name")
    @classmethod
    def _names(cls, v: dict[str, str]) -> dict[str, str]:
        if not v.get("en") or not v.get("am"):
            raise ValueError("name needs both en and am")
        return v

    @field_validator("category")
    @classmethod
    def _category(cls, v: str) -> str:
        if v not in CATEGORIES:
            raise ValueError(f"category must be one of {CATEGORIES}")
        return v

    @field_validator("document")
    @classmethod
    def _has_product_slot(cls, v: Document) -> Document:
        p = v.product()
        if p is None or p.image.placeholder != "product":
            raise ValueError("a template needs one product layer with image {'placeholder': 'product'}")
        return v


@dataclass
class Brand:
    shop_name: str = ""
    telegram: str = ""
    phone: str = ""
    colors: list[str] = field(default_factory=list)
    logo: ImageRef | None = None


def _fill_text(text: str, values: dict[str, str]) -> str:
    """Fill tokens. A layer whose tokens are all empty becomes "" (dropped): "{{price}} ብር" without a price
    must not leave a lone "ብር" on the photo."""
    tokens = TOKEN.findall(text)
    if tokens and not any(values.get(t) for t in tokens):
        return ""
    out = TOKEN.sub(lambda m: values.get(m.group(1), ""), text)
    # Tidy separators left by empty tokens: "Shop ·  · 0911" -> "Shop · 0911"
    out = re.sub(r"(\s*·\s*)+", " · ", out).strip(" ·")
    return out.strip()


def resolve(doc: Document, brand: Brand, product: ImageRef | None = None, price: str = "") -> Document:
    """Fill brand colours, brand text, price, logo and product into a template.

    Text layers that end up empty (e.g. no Telegram handle set) and logo layers without a brand logo
    are dropped.
    """
    colors = {
        "primary": (brand.colors[0] if len(brand.colors) > 0 else None)
        or doc.defaults.get("primary")
        or FALLBACK_COLORS["primary"],
        "secondary": (brand.colors[1] if len(brand.colors) > 1 else None)
        or doc.defaults.get("secondary")
        or FALLBACK_COLORS["secondary"],
    }

    def color(c: str | None) -> str | None:
        return colors[c[1:]] if c and c.startswith("@") else c

    telegram = brand.telegram.strip()
    if telegram and not telegram.startswith("@"):
        telegram = "@" + telegram
    values = {
        "shop_name": brand.shop_name.strip(),
        "telegram": telegram,
        "phone": brand.phone.strip(),
        "price": price.strip(),
    }

    bg = doc.background
    if isinstance(bg, SolidBackground | LinearBackground | RadialBackground):
        bg = bg.model_copy(update={"colors": [color(c) for c in bg.colors]})

    layers = []
    for layer in doc.layers:
        if isinstance(layer, TextLayer):
            text = _fill_text(layer.text, values)
            if not text:
                continue
            layers.append(
                layer.model_copy(
                    update={"text": text, "color": color(layer.color), "background": color(layer.background)}
                )
            )
        elif isinstance(layer, LogoLayer):
            if layer.image.brand == "logo":
                if brand.logo is None:
                    continue
                layers.append(layer.model_copy(update={"image": brand.logo}))
            else:
                layers.append(layer)
        elif isinstance(layer, ProductLayer):
            layers.append(layer.model_copy(update={"image": product}) if product else layer)
    return doc.model_copy(update={"background": bg, "layers": layers, "defaults": {}})


# ------------------------------------------------------------------------------- storage


def load_seed_files(directory: Path = SEED_DIR) -> list[TemplateIn]:
    return [
        TemplateIn.model_validate(json.loads(p.read_text(encoding="utf-8")))
        for p in sorted(directory.glob("*.json"))
    ]


def upsert(db: Session, t: TemplateIn) -> Template:
    """Create or update by slug. Every write takes a new revision so clients see the change."""
    row = db.scalar(select(Template).where(Template.slug == t.slug))
    values: dict[str, Any] = {
        "name": t.name,
        "category": t.category,
        "document": t.document.model_dump(mode="json", exclude_none=True),
        "suggested_scene": t.suggested_scene,
        "is_premium": t.is_premium,
        "sort_order": t.sort_order,
        "is_active": True,
    }
    if row is None:
        row = Template(slug=t.slug, **values)
        db.add(row)
    else:
        for k, v in values.items():
            setattr(row, k, v)
        row.revision = db.scalar(template_revision_seq.next_value())
    db.flush()
    return row


def deactivate(db: Session, slug: str) -> bool:
    row = db.scalar(select(Template).where(Template.slug == slug))
    if row is None:
        return False
    row.is_active = False
    row.revision = db.scalar(template_revision_seq.next_value())
    db.flush()
    return True


def stored_document(row: Template) -> Document:
    return Document.model_validate(row.document)
