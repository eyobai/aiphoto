"""Render a Storyboard to MP4: every frame composited on the server from the seller's real cut-outs.

Layers per frame: background plate (slow zoom) -> contact shadow -> product (programmed motion) -> text ->
end card -> watermark. Frames stream into FFmpeg (H.264, yuv420p, faststart) with the mixed soundtrack.
"""

import io
import math
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from app.compositing import backgrounds as bgs
from app.compositing import cutout as cut
from app.rendering import text as txt
from app.services.document import LinearBackground, RadialBackground, SolidBackground
from app.services.templates import Brand
from app.video import audio
from app.video.storyboard import Shot, Storyboard

FPS = 25

# Per aspect: product box (w, h fractions), floor line, headline y, bottom-text y. 9:16 keeps everything
# above the bottom ~20% that TikTok/Reels cover with captions and buttons.
LAYOUT = {
    "9:16": {"box": (0.80, 0.42), "floor": 0.66, "top": 0.15, "bottom": 0.78},
    "16:9": {"box": (0.42, 0.66), "floor": 0.88, "top": 0.11, "bottom": 0.94},
    "1:1": {"box": (0.62, 0.56), "floor": 0.84, "top": 0.10, "bottom": 0.93},
    "4:5": {"box": (0.66, 0.56), "floor": 0.84, "top": 0.10, "bottom": 0.93},
}


@dataclass
class VideoInputs:
    storyboard: Storyboard
    products: list[Image.Image]  # RGBA cut-outs, indexed by Shot.photo
    scene: Image.Image | None = None  # generated AI background, if the storyboard asks for one
    brand: Brand = field(default_factory=Brand)
    logo: Image.Image | None = None
    voice_wav: bytes | None = None
    watermark: str | None = None


def ease_out(u: float) -> float:
    return 1 - (1 - min(1.0, max(0.0, u))) ** 3


def ease_out_back(u: float) -> float:
    u = min(1.0, max(0.0, u))
    c = 1.70158
    return 1 + (c + 1) * (u - 1) ** 3 + c * (u - 1) ** 2


@dataclass(frozen=True)
class Pose:
    dx: float = 0.0  # fraction of width
    dy: float = 0.0  # fraction of height
    scale: float = 1.0
    rotation: float = 0.0  # degrees, clockwise
    alpha: float = 1.0


def pose(motion: str, t: float, seconds: float) -> Pose:
    """Where the product is at time t (s) into a shot of `seconds`. Entry 0.45 s, exit fade 0.25 s."""
    u = t / seconds
    enter = ease_out(t / 0.45)
    alpha = min(enter, 1.0, max(0.0, (seconds - t) / 0.25))
    match motion:
        case "push_in":
            return Pose(scale=0.92 + 0.14 * ease_out(u), alpha=alpha)
        case "pull_out":
            return Pose(scale=1.12 - 0.14 * ease_out(u), alpha=alpha)
        case "pan_left":
            return Pose(dx=0.14 * (1 - ease_out(u)) - 0.03 * u, alpha=alpha)
        case "pan_right":
            return Pose(dx=-0.14 * (1 - ease_out(u)) + 0.03 * u, alpha=alpha)
        case "rise":
            return Pose(dy=0.16 * (1 - ease_out(t / 0.7)) - 0.015 * math.sin(math.pi * u), alpha=alpha)
        case "spin_in":
            k = ease_out_back(t / 0.7)
            return Pose(scale=0.8 + 0.2 * k, rotation=-14 * (1 - ease_out(t / 0.7)), alpha=alpha)
        case "float":
            return Pose(dy=-0.012 * math.sin(2 * math.pi * u), scale=1.0 + 0.04 * u, alpha=alpha)
    return Pose(alpha=alpha)


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")[-6:]
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


class _Text:
    """A pre-rendered text sprite (premultiplied float RGBA) that is faded and slid into place per frame."""

    def __init__(
        self,
        text: str,
        px: int,
        W: int,
        fill: tuple,
        pill: tuple | None,
        bold: bool = True,
        halo: bool = False,
    ):
        block = txt.layout(text, "NotoSansEthiopic", bold, px, int(W * 0.9 / 0.92), pill=pill is not None)
        margin = round(px * 0.35) if halo else 0
        w, h = math.ceil(block.width) + 2 * margin, math.ceil(block.height) + 2 * margin
        sheet = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        if pill:
            ImageDraw.Draw(sheet).rounded_rectangle(
                (margin, margin, w - margin - 1, h - margin - 1), radius=(h - 2 * margin) * 0.3, fill=pill
            )
        glow = Image.new("RGBA", (w, h), (0, 0, 0, 0)) if halo else None
        for i, line in enumerate(block.lines):
            lw = txt.measure(line, "NotoSansEthiopic", bold, px)
            x, y = (w - lw) / 2, margin + block.pad_y + block.line_height * (i + 0.5)
            if glow is not None:
                txt.draw_line(
                    glow, (x, y), line, "NotoSansEthiopic", bold, px, (0, 0, 0, 150), stroke=max(1, px // 9)
                )
            txt.draw_line(sheet, (x, y), line, "NotoSansEthiopic", bold, px, fill)
        if glow is not None:
            from PIL import ImageFilter

            glow = glow.filter(ImageFilter.GaussianBlur(px * 0.12))
            glow.alpha_composite(sheet)
            sheet = glow
        arr = np.asarray(sheet, dtype=np.float32) / 255
        arr[..., :3] *= arr[..., 3:4]
        self.rgba = arr
        self.w, self.h = w, h


def _blit(frame: np.ndarray, sprite: np.ndarray, cx: float, cy: float, alpha: float) -> None:
    """Composite a premultiplied RGBA sprite centred at (cx, cy) with extra opacity `alpha` (in place)."""
    if alpha <= 0:
        return
    h, w = sprite.shape[:2]
    x0, y0 = round(cx - w / 2), round(cy - h / 2)
    fx0, fy0 = max(0, x0), max(0, y0)
    fx1, fy1 = min(frame.shape[1], x0 + w), min(frame.shape[0], y0 + h)
    if fx1 <= fx0 or fy1 <= fy0:
        return
    s = sprite[fy0 - y0 : fy1 - y0, fx0 - x0 : fx1 - x0] * alpha
    region = frame[fy0:fy1, fx0:fx1]
    region *= 1 - s[..., 3:4]
    region += s[..., :3]


class VideoRenderer:
    def __init__(self, inputs: VideoInputs):
        self.inp = inputs
        sb = inputs.storyboard
        self.sb = sb
        self.W, self.H = sb.size
        self.layout = LAYOUT[sb.aspect]
        self.duration = float(sb.duration)
        self.plate = self._plate()
        self.shot_times: list[tuple[float, float, Shot]] = []
        t = 0.0
        for shot in sb.shots:
            self.shot_times.append((t, shot.seconds, shot))
            t += shot.seconds
        self.end_start = t if sb.end_card.enabled else self.duration + 1
        self.products = [self._prepare_product(img) for img in inputs.products]
        self.texts = [self._prepare_texts(shot) for shot in sb.shots]
        self.end_card = self._prepare_end_card() if sb.end_card.enabled else None
        self.watermark = (
            _Text(
                inputs.watermark,
                round(min(self.W, self.H) * 0.03),
                self.W,
                (255, 255, 255, 220),
                None,
                halo=True,
            )
            if inputs.watermark
            else None
        )

    # ------------------------------------------------------------------- preparation

    def _plate(self) -> np.ndarray:
        """Background 12% larger than the frame, so the slow zoom never shows an edge."""
        pw, ph = round(self.W * 1.12), round(self.H * 1.12)
        bg = self.sb.background
        if isinstance(bg, SolidBackground):
            img = bgs.render_background(bgs.Solid(_rgb(bg.colors[0])), (pw, ph))
        elif isinstance(bg, LinearBackground):
            img = bgs.render_background(
                bgs.LinearGradient(_rgb(bg.colors[0]), _rgb(bg.colors[1]), bg.angle), (pw, ph)
            )
        elif isinstance(bg, RadialBackground):
            img = bgs.render_background(bgs.RadialGradient(_rgb(bg.colors[0]), _rgb(bg.colors[1])), (pw, ph))
        else:
            if self.inp.scene is None:
                raise ValueError("scene background not generated")
            img = bgs.render_background(bgs.ImageBackground(self.inp.scene), (pw, ph))
        return np.asarray(img.convert("RGB"), dtype=np.float32) / 255

    def _prepare_product(self, img: Image.Image) -> dict:
        trimmed = cut.trim(img)
        bw, bh = self.layout["box"]
        s = min(bw * self.W / trimmed.width, bh * self.H / trimmed.height)
        # Prepared 15% larger than its base size so push-ins stay sharp; motions scale down from there.
        oversample = 1.15
        w, h = max(1, round(trimmed.width * s * oversample)), max(1, round(trimmed.height * s * oversample))
        sprite = cut.decontaminate(
            cut.resize_premultiplied(trimmed, (w, h)), radius=max(2, round(min(w, h) * 0.01))
        )
        arr = np.asarray(sprite, dtype=np.float32) / 255
        arr[..., :3] *= arr[..., 3:4]
        # Soft contact shadow sprite (dark ellipse), drawn under the product's base.
        sw, sh = round(w * 1.0), max(8, round(h * 0.09))
        shadow = np.zeros((sh * 3, sw), np.float32)
        cv2.ellipse(shadow, (sw // 2, sh * 3 // 2), (round(sw * 0.46), sh // 2), 0, 0, 360, 1.0, -1)
        k = max(3, (sh // 2) | 1)
        shadow = cv2.GaussianBlur(shadow, (k * 2 + 1, k * 2 + 1), 0) * 0.42
        sh_rgba = np.zeros((*shadow.shape, 4), np.float32)
        sh_rgba[..., 3] = shadow
        return {"rgba": arr, "w": w, "h": h, "oversample": oversample, "shadow": sh_rgba}

    def _prepare_texts(self, shot: Shot) -> dict:
        accent = (*_rgb(self.sb.accent), 255)
        head_px = round(min(self.W, self.H) * (0.075 if self.H >= self.W else 0.065))
        out: dict = {}
        if shot.headline.strip():
            out["head"] = _Text(shot.headline, head_px, self.W, (255, 255, 255, 255), accent)
        if shot.subline.strip():
            # White on a translucent dark pill: readable on light and dark backgrounds alike.
            out["sub"] = _Text(
                shot.subline, round(head_px * 0.62), self.W, (255, 255, 255, 255), (0, 0, 0, 120), bold=False
            )
        return out

    def _prepare_end_card(self) -> dict:
        b, ec = self.inp.brand, self.sb.end_card
        accent = (*_rgb(self.sb.accent), 255)
        unit = round(min(self.W, self.H) * 0.06)
        parts: list[tuple[str, _Text | np.ndarray]] = []
        if self.inp.logo is not None:
            logo = self.inp.logo.convert("RGBA")
            lw = round(min(self.W, self.H) * 0.24)
            logo = cut.resize_premultiplied(logo, (lw, max(1, round(lw * logo.height / logo.width))))
            arr = np.asarray(logo, dtype=np.float32) / 255
            arr[..., :3] *= arr[..., 3:4]
            parts.append(("logo", arr))
        if b.shop_name:
            parts.append(("shop", _Text(b.shop_name, round(unit * 1.1), self.W, (255, 255, 255, 255), None)))
        if ec.price:
            parts.append(("price", _Text(ec.price, round(unit * 1.25), self.W, (255, 255, 255, 255), accent)))
        if ec.cta:
            parts.append(
                ("cta", _Text(ec.cta, round(unit * 0.8), self.W, (20, 20, 20, 255), (255, 255, 255, 235)))
            )
        contact = " · ".join(x for x in (b.telegram and ("@" + b.telegram.lstrip("@")), b.phone) if x)
        if contact:
            parts.append(
                (
                    "contact",
                    _Text(contact, round(unit * 0.62), self.W, (255, 255, 255, 230), None, bold=False),
                )
            )
        return {"parts": parts, "gap": round(unit * 0.45)}

    # ----------------------------------------------------------------------- frames

    def background(self, t: float) -> np.ndarray:
        """Slow continuous zoom (1.0 -> 1.08) over the whole video, centred."""
        z = 1.0 + 0.08 * (t / self.duration)
        ph, pw = self.plate.shape[:2]
        # The plate is 12% larger than the frame: at z = 1 its centre shows 1:1, larger z zooms in.
        m = np.array([[z, 0, self.W / 2 - z * pw / 2], [0, z, self.H / 2 - z * ph / 2]], np.float32)
        return cv2.warpAffine(
            self.plate, m, (self.W, self.H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT
        )

    def _space(self, shot: Shot, sprites: dict) -> tuple[float, float]:
        """(floor line px, tallest the product may be px) for a shot, keeping it clear of the shot's text.

        Bottom text: the product stands higher so the text fits under it. Top text: the product may not reach
        up into the text block, so a tall product is shown a little smaller on that shot.
        """
        floor = self.layout["floor"] * self.H
        items = [sprites[k] for k in ("head", "sub") if k in sprites]
        if not items:
            return floor, floor
        gap = round(self.H * 0.012)
        total = sum(sp.h for sp in items) + gap * (len(items) - 1)
        if shot.text_position == "bottom":
            floor = min(floor, self.layout["bottom"] * self.H + items[-1].h / 2 - total - 2.5 * gap)
            return floor, floor
        text_bottom = self.layout["top"] * self.H - items[0].h / 2 + total
        return floor, floor - text_bottom - 2 * gap

    def _product(self, frame: np.ndarray, prod: dict, p: Pose, floor: float, max_h: float) -> None:
        if p.alpha <= 0:
            return
        bh_base = prod["h"] / prod["oversample"]
        # Peak size of the motion must still fit under the text: shrink the whole shot if needed.
        fit = min(1.0, max(0.3, max_h / (bh_base * 1.08)))
        if fit < 1.0:
            p = Pose(dx=p.dx, dy=p.dy, scale=p.scale * fit, rotation=p.rotation, alpha=p.alpha)
        cx = self.W / 2 + p.dx * self.W
        cy = floor - bh_base / 2 + p.dy * self.H
        s = p.scale / prod["oversample"]
        # Shadow first: follows the product horizontally and in size, stays on the floor.
        sh = prod["shadow"]
        shs = (
            cv2.resize(sh, None, fx=p.scale, fy=p.scale, interpolation=cv2.INTER_LINEAR)
            if p.scale != 1
            else sh
        )
        lift = max(0.0, -p.dy * self.H)  # product lifted above the floor -> fainter shadow
        _blit(frame, shs, cx, floor - bh_base * 0.01, p.alpha * max(0.2, 1 - lift / (0.15 * self.H)))
        m = cv2.getRotationMatrix2D((prod["w"] / 2, prod["h"] / 2), -p.rotation, s)
        # Keep the product's base on the floor while it scales (scale about the bottom centre).
        m[0, 2] += cx - prod["w"] / 2
        m[1, 2] += cy - prod["h"] / 2 + (bh_base / 2) * (1 - p.scale)
        layer = cv2.warpAffine(
            prod["rgba"], m, (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0)
        )
        layer *= p.alpha
        frame *= 1 - layer[..., 3:4]
        frame += layer[..., :3]

    def _texts(
        self, frame: np.ndarray, sprites: dict, shot: Shot, t: float, seconds: float, floor: float
    ) -> None:
        """Headline then subline, stacked; anchored at the top band or the bottom band; fade and slide in."""
        items = [sprites[k] for k in ("head", "sub") if k in sprites]
        if not items:
            return
        gap = round(self.H * 0.012)
        if shot.text_position == "top":
            y = self.layout["top"] * self.H - items[0].h / 2
        else:  # just under the product's floor line (see _space), so it never covers the product
            y = floor + gap * 2.5
        for i, sp in enumerate(items):
            start = 0.15 + 0.12 * i
            k = ease_out((t - start) / 0.35)
            a = k * min(1.0, max(0.0, (seconds - t) / 0.2))
            _blit(frame, sp.rgba, self.W / 2, y + sp.h / 2 + (1 - k) * 0.03 * self.H, a)
            y += sp.h + gap

    def _end_card(self, frame: np.ndarray, t: float) -> None:
        u = ease_out((t - self.end_start) / 0.35)
        dark = np.array(_rgb(self.sb.accent), np.float32) / 255 * 0.25
        frame *= 1 - 0.62 * u
        frame += dark * 0.62 * u
        card = self.end_card
        heights = [(p.h if isinstance(p, _Text) else p.shape[0]) for _, p in card["parts"]]
        total = sum(heights) + card["gap"] * (len(heights) - 1)
        y = self.H / 2 - total / 2 + (1 - u) * 0.03 * self.H
        for (_, part), h in zip(card["parts"], heights, strict=True):
            sprite = part.rgba if isinstance(part, _Text) else part
            _blit(frame, sprite, self.W / 2, y + h / 2, u)
            y += h + card["gap"]

    def frame(self, t: float) -> np.ndarray:
        f = self.background(t)
        for start, seconds, shot in self.shot_times:
            if start <= t < start + seconds:
                local = t - start
                sprites = self.texts[self.sb.shots.index(shot)]
                floor, max_h = self._space(shot, sprites)
                product = self.products[shot.photo % len(self.products)]
                self._product(f, product, pose(shot.motion, local, seconds), floor, max_h)
                self._texts(f, sprites, shot, local, seconds, floor)
        if self.end_card and t >= self.end_start:
            self._end_card(f, t)
        if self.watermark:
            _blit(
                f,
                self.watermark.rgba,
                self.W - self.watermark.w / 2 - self.W * 0.02,
                self.H - self.watermark.h / 2 - self.W * 0.02,
                1,
            )
        return f

    # ----------------------------------------------------------------------- output

    def render(self, out_path: Path, on_progress: Callable[[float], None] | None = None) -> bytes:
        """Write the MP4 to out_path; returns a JPEG poster frame."""
        frames = int(round(self.duration * FPS))
        voice = audio.fit_voice(self.inp.voice_wav, self.duration - 0.6) if self.inp.voice_wav else None
        sound = audio.mix(self.duration, audio.music(self.sb.music, self.duration), voice)
        poster_t = self.shot_times[0][1] * 0.6
        poster = None
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "audio.wav"
            wav.write_bytes(sound)
            cmd = [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{self.W}x{self.H}", "-r", str(FPS), "-i", "-",
                "-i", str(wav),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                "-profile:v", "high",
                "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
                "-t", f"{self.duration:.3f}", "-shortest",
                str(out_path),
            ]  # fmt: skip
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
            assert proc.stdin is not None
            try:
                for i in range(frames):
                    t = i / FPS
                    rgb = (np.clip(self.frame(t), 0, 1) * 255 + 0.5).astype(np.uint8)
                    if poster is None and t >= poster_t:
                        buf = io.BytesIO()
                        Image.fromarray(rgb).save(buf, "JPEG", quality=85)
                        poster = buf.getvalue()
                    proc.stdin.write(rgb.tobytes())
                    if on_progress and i % FPS == 0:
                        on_progress(i / frames)
                proc.stdin.close()
            except BrokenPipeError:
                pass
            err = proc.stderr.read().decode() if proc.stderr else ""
            if proc.wait(timeout=120) != 0:
                raise RuntimeError(f"ffmpeg failed: {err[-500:]}")
        return poster or b""
