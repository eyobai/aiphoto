"""Deterministic compositing: product cut-out + background -> export. No AI in here."""

from app.compositing.backgrounds import (
    Background,
    ImageBackground,
    LinearGradient,
    RadialGradient,
    Solid,
    parse_background,
    parse_color,
)
from app.compositing.cutout import EmptyCutout
from app.compositing.pipeline import CompositeOptions, CompositeResult, composite, encode_jpeg, export, place
from app.compositing.presets import PRESETS, ExportPreset

__all__ = [
    "PRESETS",
    "Background",
    "CompositeOptions",
    "CompositeResult",
    "EmptyCutout",
    "ExportPreset",
    "ImageBackground",
    "LinearGradient",
    "RadialGradient",
    "Solid",
    "composite",
    "encode_jpeg",
    "export",
    "parse_background",
    "parse_color",
    "place",
]
