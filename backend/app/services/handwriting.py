from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path
from typing import Tuple

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw, ImageFont


_CANDIDATE_FONTS = [
    "/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf",
    "/System/Library/Fonts/Supplemental/ChalkboardSE.ttc",
    "/System/Library/Fonts/MarkerFelt.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    c = hex_color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (255, 255, 255)
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


@lru_cache(maxsize=16)
def _load_font(font_size: int, style: str = "handwriting") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if style == "text":
        candidates = [
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            *_CANDIDATE_FONTS,
        ]
    else:
        candidates = _CANDIDATE_FONTS

    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, font_size)
            except Exception:
                continue
    return ImageFont.load_default()


@lru_cache(maxsize=256)
def render_text_bitmap(
    content: str,
    font_size: int,
    color_hex: str,
    style: str = "handwriting",
) -> np.ndarray:
    """Render text or LaTeX-like math expression into an RGBA numpy array."""
    if not content.strip():
        return np.zeros((10, 10, 4), dtype=np.uint8)

    # Use matplotlib mathtext if explicit $...$ LaTeX is provided
    if "$" in content:
        try:
            fig = plt.figure(figsize=(0.01, 0.01), dpi=150)
            fig.patch.set_alpha(0.0)
            ax = fig.add_axes([0, 0, 1, 1])
            ax.axis("off")
            ax.text(
                0,
                0.5,
                content,
                fontsize=max(12, int(font_size * 0.55)),
                color=color_hex,
                va="center",
                ha="left",
            )
            buf = io.BytesIO()
            fig.savefig(buf, format="png", transparent=True, bbox_inches="tight", pad_inches=0.08)
            plt.close(fig)
            buf.seek(0)
            pil_img = Image.open(buf).convert("RGBA")
            return np.array(pil_img, dtype=np.uint8)
        except Exception:
            plt.close("all")

    font = _load_font(font_size, style=style)
    rgb = hex_to_rgb(color_hex)

    # Measure bounding box (supports multi-line wrapped text)
    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy)
    line_spacing = max(6, int(font_size * 0.25))
    bbox = draw.multiline_textbbox((0, 0), content, font=font, spacing=line_spacing)
    tw = max(16, bbox[2] - bbox[0] + 16)
    th = max(16, bbox[3] - bbox[1] + 16)

    canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.multiline_text(
        (8 - bbox[0], 8 - bbox[1]),
        content,
        font=font,
        fill=(*rgb, 255),
        spacing=line_spacing,
    )
    return np.array(canvas, dtype=np.uint8)


def composite_handwriting(
    frame_rgb: np.ndarray,
    content: str,
    x: int,
    y: int,
    font_size: int,
    color_hex: str,
    progress: float,
    style: str = "handwriting",
    show_pen_tip: bool = True,
) -> None:
    """Composite a progressively revealed handwriting/text bitmap onto frame_rgb in-place."""
    if progress <= 0.0 or not content.strip():
        return

    bitmap = render_text_bitmap(content, font_size, color_hex, style=style)
    bh, bw = bitmap.shape[:2]
    fh, fw = frame_rgb.shape[:2]

    if x >= fw or y >= fh:
        return

    # Clip to frame bounds
    x1 = max(0, x)
    y1 = max(0, y)
    x2 = min(fw, x + bw)
    y2 = min(fh, y + bh)
    if x2 <= x1 or y2 <= y1:
        return

    bx1 = x1 - x
    by1 = y1 - y
    bx2 = bx1 + (x2 - x1)
    by2 = by1 + (y2 - y1)

    sub = bitmap[by1:by2, bx1:bx2]
    alpha = sub[:, :, 3:4].astype(np.float32) / 255.0

    if progress < 1.0:
        # Progressive slanted wipe simulating natural pen sweep left-to-right
        cw = sub.shape[1]
        ch = sub.shape[0]
        xs = np.linspace(0.0, 1.0, cw, dtype=np.float32)[None, :]
        ys = np.linspace(0.0, 0.08, ch, dtype=np.float32)[:, None]
        frontier = progress * 1.08
        feather = np.clip((frontier - (xs + ys)) / 0.06, 0.0, 1.0)[:, :, None]
        alpha = alpha * feather

    roi = frame_rgb[y1:y2, x1:x2].astype(np.float32)
    fg = sub[:, :, :3].astype(np.float32)
    blended = fg * alpha + roi * (1.0 - alpha)
    frame_rgb[y1:y2, x1:x2] = blended.astype(np.uint8)

    # Draw subtle pen tip indicator while actively writing
    if show_pen_tip and 0.02 < progress < 0.98:
        pen_x = min(fw - 6, max(6, x + int(bw * progress)))
        # Find active ink y near pen_x for realistic vertical tracking
        col_idx = min(bw - 1, max(0, int(bw * progress)))
        ink_ys = np.where(bitmap[:, col_idx, 3] > 32)[0]
        if len(ink_ys) > 0:
            pen_y = min(fh - 6, max(6, y + int(np.mean(ink_ys))))
        else:
            pen_y = min(fh - 6, max(6, y + bh // 2))
        cv2.circle(frame_rgb, (pen_x, pen_y), 5, (250, 204, 21), -1, lineType=cv2.LINE_AA)
        cv2.circle(frame_rgb, (pen_x, pen_y), 8, (255, 255, 255), 1, lineType=cv2.LINE_AA)
