import os
from datetime import datetime
from io import BytesIO
from math import floor
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

import qrcode
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps


SHOT_COUNT = 6
PICK_COUNT = 4
RATIOS = {"landscape": (4, 3), "portrait": (3, 4)}
FRAME_ORIENTATIONS = {"2x2": "portrait", "1x4": "landscape"}
LOGO_FONT = Path(__file__).resolve().parent / "static" / "fonts" / "Pretendard-ExtraBold.woff2"
FILTERS = ("none", "soft", "film", "vivid", "fade", "mono")
COLORS = ("#000000", "#ffffff", "#cfc4ee")
# Width, height, columns, rows, padding, gutter, footer, logo, date, QR.
LAYOUTS = {
    "2x2": (1200, 1800, 2, 2, 48, 24, 240, 64, 24, 150),
    "1x4": (600, 1800, 1, 4, 36, 18, 220, 40, 19, 120),
}


def layout(frame: str) -> dict:
    width, height, cols, rows, pad, gap, foot, logo, date, qr = LAYOUTS[frame]
    rw, rh = RATIOS[FRAME_ORIENTATIONS[frame]]
    scale = floor(min((width - pad * 2 - gap * (cols - 1)) / (cols * rw),
                      (height - pad - foot - gap * (rows - 1)) / (rows * rh)))
    tile_w, tile_h = rw * scale, rh * scale
    left = (width - cols * tile_w - (cols - 1) * gap) // 2
    top = pad + (height - foot - pad - rows * tile_h - (rows - 1) * gap) // 2
    cells = [(left + c * (tile_w + gap), top + r * (tile_h + gap), tile_w, tile_h)
             for r in range(rows) for c in range(cols)]
    baseline = height - foot + (foot - logo * .75 - date * 1.8) / 2 + logo * .75
    return {
        "width": width, "height": height, "ratio": (rw, rh), "cells": cells, "pad": pad, "logo": logo,
        "date": date, "baseline": baseline, "qr": (width - pad - qr, height - foot + (foot - qr) // 2, qr),
    }


def crop(frame: Image.Image, orientation: str) -> Image.Image:
    rw, rh = RATIOS[orientation]
    scale = min(frame.width // rw, frame.height // rh)
    width, height = rw * scale, rh * scale
    x, y = (frame.width - width) // 2, (frame.height - height) // 2
    return frame.crop((x, y, x + width, y + height))


def _contrast(image: Image.Image, amount: float) -> Image.Image:
    table = [max(0, min(255, round(127.5 + (i - 127.5) * amount))) for i in range(256)]
    return image.point(table * 3)


def _sepia(image: Image.Image, amount: float) -> Image.Image:
    matrix = (.393, .769, .189, .349, .686, .168, .272, .534, .131)
    coefficients = [weight * amount + (1 - amount if index in (0, 4, 8) else 0)
                    for index, weight in enumerate(matrix)]
    return image.convert("RGB", tuple(coefficients[:3] + [0] + coefficients[3:6] + [0]
                                      + coefficients[6:] + [0]))


def colorize(image: Image.Image, key: str) -> Image.Image:
    if key == "soft":
        image = ImageEnhance.Brightness(image).enhance(1.1)
        return ImageEnhance.Color(_contrast(image, .92)).enhance(.9)
    if key == "film":
        image = ImageEnhance.Color(_sepia(image, .22)).enhance(1.15)
        return ImageEnhance.Brightness(_contrast(image, 1.05)).enhance(1.02)
    if key == "vivid":
        return _contrast(ImageEnhance.Color(image).enhance(1.45), 1.12)
    if key == "fade":
        image = ImageEnhance.Color(_sepia(image, .45)).enhance(.75)
        return ImageEnhance.Brightness(_contrast(image, .9)).enhance(1.06)
    if key == "mono":
        return _contrast(ImageOps.grayscale(image).convert("RGB"), 1.15)
    return image


def compose(
    photos: list[Image.Image], filter_key: str, frame: str, color: str, taken_at: datetime,
) -> Image.Image:
    if len(photos) != PICK_COUNT:
        raise ValueError("Choose four photos before composing")
    spec = layout(frame)
    canvas = Image.new("RGB", (spec["width"], spec["height"]), color)
    for photo, (x, y, width, height) in zip(photos, spec["cells"], strict=True):
        tile = photo.resize((width, height), Image.Resampling.LANCZOS)
        canvas.paste(colorize(tile, filter_key), (x, y))
    draw = ImageDraw.Draw(canvas)
    text = "#000000" if color != COLORS[0] else "#ffffff"
    draw.text((spec["pad"], spec["baseline"]), "Four Frame", fill=text,
              font=ImageFont.truetype(LOGO_FONT, spec["logo"]), anchor="ls")
    draw.text((spec["pad"], spec["baseline"] + spec["date"] * 1.8),
              taken_at.strftime("%Y.%m.%d"), fill=text,
              font=ImageFont.load_default(size=spec["date"]), anchor="ls")
    return canvas


def jpeg_bytes(image: Image.Image, quality: int = 92) -> bytes:
    buffer = BytesIO()
    image.save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def with_share_code(path: Path, share_url: str) -> BytesIO | None:
    with Image.open(path) as image:
        for frame, (width, height, *_) in LAYOUTS.items():
            if image.size != (width, height):
                continue
            x, y, size = layout(frame)["qr"]
            code = qrcode.QRCode(border=4)
            code.add_data(share_url)
            code.make()
            code.box_size = max(1, size // (code.modules_count + 8))
            symbol = code.make_image().get_image().convert("RGB")
            offset = (size - symbol.width) // 2
            image.paste("#ffffff", (x, y, x + size, y + size))
            image.paste(symbol, (x + offset, y + offset))
            return BytesIO(jpeg_bytes(image))
    return None


class PhotoStore:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)

    def save(
        self, photos: list[Image.Image], filter_key: str, frame: str, color: str,
    ) -> str:
        photo_id = uuid4().hex
        photo = compose(photos, filter_key, frame, color, datetime.now().astimezone())
        with NamedTemporaryFile(dir=self.directory, delete=False) as temporary:
            pending = Path(temporary.name)
            try:
                photo.save(temporary, "JPEG", quality=95, optimize=True)
                temporary.close()
                os.replace(pending, self.directory / f"{photo_id}.jpg")
            finally:
                pending.unlink(missing_ok=True)
        return photo_id
