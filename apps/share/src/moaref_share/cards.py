"""Share cards (product doc §3 "link, card and tracking"): square 1080×1080 and story 1080×1920.

PNG under 400 KB with the company, the job, its city, the campaign label, a QR code to the link
and — only if the referrer allowed it — their name. Persian is shaped and reordered in Python
(arabic-reshaper + python-bidi) so every pod renders the same pixels; digits are Persian. No
data about any candidate is ever on a card.
"""

import io
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from typing import Any, Literal

import arabic_reshaper
import segno
from bidi import get_display
from PIL import Image, ImageDraw, ImageFont

from moaref_common.persian import to_persian_digits

Variant = Literal["square", "story"]
SIZES: dict[Variant, tuple[int, int]] = {"square": (1080, 1080), "story": (1080, 1920)}
INK = (11, 16, 32)
PAPER = (246, 244, 239)
VIOLET = (139, 92, 246)
COPPER = (255, 154, 77)
MUTED = (182, 188, 207)
MAX_BYTES = 400_000


@dataclass(frozen=True, slots=True)
class Card:
    company: str
    job_title: str
    city: str | None
    campaign: str | None
    referrer: str | None
    url: str
    accent: tuple[int, int, int] = VIOLET

    @classmethod
    def from_link(cls, data: dict[str, Any], url: str) -> Card:
        job = data.get("job") or {}
        company = data.get("company") or {}
        campaign = data.get("campaign") or {}
        return cls(
            company=str(company.get("name") or ""),
            job_title=str(job.get("title") or ""),
            city=job.get("city"),
            campaign=campaign.get("name"),
            referrer=data.get("referrer_name"),
            url=url,
            accent=parse_hex(company.get("accent")) or VIOLET,
        )


def parse_hex(value: object) -> tuple[int, int, int] | None:
    if not isinstance(value, str) or len(value) != 7 or not value.startswith("#"):
        return None
    try:
        return (int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16))
    except ValueError:
        return None


@lru_cache(maxsize=16)
def font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "Vazirmatn-Bold.ttf" if bold else "Vazirmatn-Regular.ttf"
    with resources.as_file(resources.files("moaref_share") / "fonts" / name) as path:
        return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.BASIC)


def shape(text: str) -> str:
    """Logical Persian → visual glyph order with joined letter forms; digits become Persian."""
    return str(get_display(arabic_reshaper.reshape(to_persian_digits(text))))


def wrap(text: str, face: ImageFont.FreeTypeFont, width: int, max_lines: int) -> list[str]:
    """Break on words (in logical order) so each shaped line fits; the last line gets "…"."""
    words, lines, current = text.split(), list[str](), ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if face.getlength(shape(candidate)) <= width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(" .،") + "…"
    return lines


def _right(
    draw: ImageDraw.ImageDraw,
    y: int,
    text: str,
    face: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    right: int,
) -> int:
    visual = shape(text)
    width = face.getlength(visual)
    draw.text((right - width, y), visual, font=face, fill=fill)
    box = face.getbbox(visual)
    return int(box[3] - box[1])


def qr_image(url: str, box: int) -> Image.Image:
    buffer = io.BytesIO()
    segno.make(url, error="m").save(
        buffer, kind="png", scale=12, border=2, dark="#0B1020", light="#FFFFFF"
    )
    buffer.seek(0)
    return Image.open(buffer).convert("RGB").resize((box, box), Image.Resampling.NEAREST)


def render(card: Card, variant: Variant) -> bytes:
    width, height = SIZES[variant]
    image = Image.new("RGB", (width, height), INK)
    draw = ImageDraw.Draw(image)
    margin = 84
    right = width - margin
    # accent band and a soft glow — the brand's dark canvas
    draw.rectangle((0, 0, width, 18), fill=card.accent)
    for step in range(10):
        alpha = 10 - step
        radius = 520 - step * 34
        glow = tuple(int(INK[i] + (card.accent[i] - INK[i]) * alpha / 40) for i in range(3))
        draw.ellipse(
            (width - radius, -radius // 2, width + radius, radius + radius // 2), fill=glow
        )
    y = margin + (40 if variant == "square" else 160)
    y += _right(draw, y, card.company, font(44, bold=True), PAPER, right) + 36
    y += _right(draw, y, "استخدام می‌کنیم", font(36), MUTED, right) + 28
    title_face = font(84 if variant == "square" else 96, bold=True)
    for line in wrap(card.job_title, title_face, width - 2 * margin, 3):
        y += _right(draw, y, line, title_face, PAPER, right) + 26
    if card.city:
        y += 14
        y += _right(draw, y, card.city, font(40), MUTED, right) + 18
    if card.campaign:
        label = shape(card.campaign)
        face = font(34, bold=True)
        pad = 22
        w = int(face.getlength(label)) + 2 * pad
        draw.rounded_rectangle((right - w, y + 18, right, y + 18 + 70), radius=35, fill=COPPER)
        draw.text((right - w + pad, y + 28), label, font=face, fill=INK)
        y += 110
    qr_box = 300 if variant == "square" else 420
    qr_top = height - margin - qr_box - (0 if variant == "square" else 140)
    image.paste(qr_image(card.url, qr_box), (margin, qr_top))
    footer_y = qr_top + qr_box - 120
    if card.referrer:
        _right(draw, footer_y - 70, f"معرفی از طرف {card.referrer}", font(36), PAPER, right)
    _right(draw, footer_y, "با این کد یا لینک اقدام کنید", font(32), MUTED, right)
    _right(draw, footer_y + 54, "معرف · رسانا", font(32, bold=True), card.accent, right)
    out = io.BytesIO()
    image.quantize(colors=128, method=Image.Quantize.MEDIANCUT).save(
        out, format="PNG", optimize=True
    )
    data = out.getvalue()
    if len(data) > MAX_BYTES:  # pragma: no cover - guard; the design stays far below it
        out = io.BytesIO()
        image.quantize(colors=48).save(out, format="PNG", optimize=True)
        data = out.getvalue()
    return data


def qr_svg(url: str) -> bytes:
    buffer = io.BytesIO()
    segno.make(url, error="m").save(
        buffer, kind="svg", scale=8, border=2, dark="#0B1020", light="#FFFFFF", xmldecl=False
    )
    return buffer.getvalue()
