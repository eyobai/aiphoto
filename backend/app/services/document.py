"""The editor document (layer JSON), validated. Shared by templates, batch rendering and the clients
(web: web/src/editor/document.ts, Android: mobile/lib/editor/document.dart).

Coordinates are resolution-independent: x, y are the layer centre as fractions of canvas width/height;
image `width` and text `size` are fractions of the canvas width; rotation is in radians.

Templates may also use:
  * colours "@primary" / "@secondary": the seller's brand colours (fallbacks in `defaults`)
  * text tokens {{shop_name}} {{telegram}} {{phone}} {{price}}
  * image {"brand": "logo"} for the seller's logo, {"placeholder": "product"} for the product photo
"""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DOCUMENT_VERSION = 1
HEX = re.compile(r"^#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
BRAND_COLOR = re.compile(r"^@(primary|secondary)$")
ASPECT = re.compile(r"^\d{1,2}:\d{1,2}$")
FONTS = ("NotoSansEthiopic", "NotoSerifEthiopic", "AbyssinicaSIL", "NotoSans", "BebasNeue")


def _color(v: str) -> str:
    if not (HEX.match(v) or BRAND_COLOR.match(v)):
        raise ValueError(f"not a colour: {v!r} (use #RRGGBB or @primary/@secondary)")
    return v


Color = Annotated[str, Field(max_length=12)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ImageRef(_Model):
    asset_id: str | None = None
    url: str | None = Field(default=None, max_length=2048)
    local: str | None = Field(default=None, max_length=128)
    brand: Literal["logo"] | None = None
    placeholder: Literal["product"] | None = None

    @property
    def key(self) -> str:
        return self.asset_id or self.local or self.url or self.brand or self.placeholder or ""


class SolidBackground(_Model):
    type: Literal["solid"]
    colors: list[Color] = Field(min_length=1, max_length=1)

    _check = field_validator("colors")(lambda cls, v: [_color(c) for c in v])


class LinearBackground(_Model):
    type: Literal["linear"]
    colors: list[Color] = Field(min_length=2, max_length=2)
    angle: float = 90

    _check = field_validator("colors")(lambda cls, v: [_color(c) for c in v])


class RadialBackground(_Model):
    type: Literal["radial"]
    colors: list[Color] = Field(min_length=2, max_length=2)

    _check = field_validator("colors")(lambda cls, v: [_color(c) for c in v])


class ImageBackground(_Model):
    type: Literal["image"]
    image: ImageRef


class SceneBackground(_Model):
    """An AI scene still to be generated (batch jobs): replaced by an image background before rendering."""

    type: Literal["scene"]
    preset: str | None = Field(default=None, max_length=64)
    prompt: str | None = Field(default=None, max_length=300)
    seed: int = Field(default=0, ge=0, le=2**31 - 1)


Background = Annotated[
    SolidBackground | LinearBackground | RadialBackground | ImageBackground | SceneBackground,
    Field(discriminator="type"),
]


class _Layer(_Model):
    id: str = Field(max_length=64)
    x: float = Field(ge=-1, le=2)
    y: float = Field(ge=-1, le=2)
    rotation: float = 0


class ProductLayer(_Layer):
    type: Literal["product"]
    image: ImageRef
    width: float = Field(gt=0, le=2)
    shadow: Literal["none", "contact", "soft"] = "contact"


class TextLayer(_Layer):
    type: Literal["text"]
    text: str = Field(max_length=300)
    font: str = "NotoSansEthiopic"
    bold: bool = True
    size: float = Field(default=0.07, gt=0, le=0.5)
    color: Color = "#111111"
    background: Color | None = None
    align: Literal["left", "center", "right"] = "center"

    @field_validator("font")
    @classmethod
    def _font(cls, v: str) -> str:
        if v not in FONTS:
            raise ValueError(f"unknown font {v!r}")
        return v

    @field_validator("color", "background")
    @classmethod
    def _colors(cls, v: str | None) -> str | None:
        return None if v is None else _color(v)


class LogoLayer(_Layer):
    type: Literal["logo"]
    image: ImageRef
    width: float = Field(default=0.18, gt=0, le=1)


Layer = Annotated[ProductLayer | TextLayer | LogoLayer, Field(discriminator="type")]


class Document(_Model):
    version: int = Field(default=DOCUMENT_VERSION, ge=1, le=DOCUMENT_VERSION)
    aspect: str = "4:5"
    background: Background
    layers: list[Layer] = Field(default_factory=list, max_length=30)
    # Template only: fallback brand colours when the seller has none.
    defaults: dict[Literal["primary", "secondary"], Color] = Field(default_factory=dict)

    @field_validator("aspect")
    @classmethod
    def _aspect(cls, v: str) -> str:
        if not ASPECT.match(v) or "0" in v.split(":"):
            raise ValueError("aspect must look like 4:5")
        return v

    @property
    def aspect_value(self) -> float:
        w, h = self.aspect.split(":")
        return int(w) / int(h)

    def product(self) -> ProductLayer | None:
        return next((layer for layer in self.layers if isinstance(layer, ProductLayer)), None)


def place_product(
    image: ImageRef, product_aspect: float, canvas_aspect: float, **extra: object
) -> ProductLayer:
    """Default placement, identical to web/mobile: fit 0.72 x 0.62 of the canvas, stand on 86% height."""
    width = min(0.72, 0.62 * product_aspect / canvas_aspect)
    height_fraction = width * canvas_aspect / product_aspect
    return ProductLayer(
        id="product", type="product", x=0.5, y=0.86 - height_fraction / 2, image=image, width=width, **extra
    )
