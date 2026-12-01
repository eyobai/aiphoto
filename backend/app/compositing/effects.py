"""Shadows and edge light wrap. All maps are float32 arrays in 0..1, the size of the canvas."""

import cv2
import numpy as np


def _odd(n: float) -> int:
    n = max(3, int(n))
    return n if n % 2 else n + 1


def contact_shadow(
    canvas_size: tuple[int, int], box: tuple[int, int, int, int], strength: float
) -> np.ndarray:
    """Soft dark ellipse where the product touches the surface, plus a tighter core.

    box = (x, y, w, h) of the placed product.
    """
    cw, ch = canvas_size
    x, y, w, h = box
    cx, bottom = x + w / 2, y + h
    shadow = np.zeros((ch, cw), np.float32)
    layers = (
        # (half-width, half-height, blur, opacity) relative to the product box
        (0.48 * w, max(3.0, 0.045 * h), 0.06 * h, 0.40),
        (0.38 * w, max(2.0, 0.015 * h), 0.015 * h, 0.35),
    )
    for rx, ry, blur, opacity in layers:
        mask = np.zeros((ch, cw), np.uint8)
        cv2.ellipse(
            mask, (int(cx), int(bottom - ry * 0.3)), (int(rx), int(ry)), 0, 0, 360, 255, -1, cv2.LINE_AA
        )
        k = _odd(blur * 2)
        layer = cv2.GaussianBlur(mask.astype(np.float32) / 255.0, (k, k), 0)
        shadow = 1 - (1 - shadow) * (1 - layer * opacity)
    return np.clip(shadow * strength, 0, 1)


def soft_shadow(product_alpha: np.ndarray, box: tuple[int, int, int, int], strength: float) -> np.ndarray:
    """Blurred silhouette offset down and right: a studio product on a backdrop."""
    _, _, w, h = box
    size = max(w, h)
    dx, dy = int(0.015 * size), int(0.03 * size)
    shifted = np.zeros_like(product_alpha)
    ch, cw = product_alpha.shape
    shifted[dy:, dx:] = product_alpha[: ch - dy, : cw - dx]
    k = _odd(0.06 * size)
    return np.clip(cv2.GaussianBlur(shifted, (k, k), 0) * 0.35 * strength, 0, 1)


def apply_shadow(background: np.ndarray, shadow: np.ndarray) -> np.ndarray:
    """Darken the background under the shadow, keeping its hue (not a flat grey overlay)."""
    return background * (1 - 0.8 * shadow[..., None])


def light_wrap(
    product_rgb: np.ndarray, product_alpha: np.ndarray, background: np.ndarray, width: float, strength: float
) -> np.ndarray:
    """Let a little background colour spill onto the product's outer rim so it sits in the scene.

    Only a thin band just inside the edge changes; the product's interior keeps its exact pixels.
    """
    k = _odd(width * 2)
    inside = cv2.GaussianBlur(product_alpha, (k, k), 0)
    band = np.clip(product_alpha * (1 - inside) * 2.5, 0, 1)
    band[inside > 0.995] = 0  # interior: every neighbour is opaque -> exact original pixels
    if not band.any():
        return product_rgb
    outside = 1 - product_alpha
    kb = _odd(width * 4)
    wrap = cv2.GaussianBlur(background * outside[..., None], (kb, kb), 0) / np.maximum(
        cv2.GaussianBlur(outside, (kb, kb), 0)[..., None], 1e-4
    )
    t = (band * strength)[..., None]
    return product_rgb * (1 - t) + wrap * t
