import os
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from PIL import Image, ImageDraw, ImageFont, ImageOps


SHOT_COUNT = 4
THEMES = {
    "cream": ("#fff5de", "#231d33", "#bd4036", False),
    "mono": ("#151515", "#fbfbfb", "#d9d9d9", True),
}


def compose(frames: list[Image.Image], theme: str, taken_at: datetime) -> Image.Image:
    if len(frames) != SHOT_COUNT:
        raise ValueError("A four-shot photo requires exactly four frames")
    background, text, accent, monochrome = THEMES[theme]
    photo_width, photo_height = 520, 390
    margin, gap, header, footer = 34, 18, 104, 66
    width = 2 * photo_width + gap + 2 * margin
    height = header + 2 * photo_height + gap + footer
    canvas = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(canvas)
    draw.text((margin, 27), "FOUR FRAME", font=ImageFont.load_default(size=40), fill=text)
    draw.text((width - margin, 42), "01 / 04", anchor="ra",
              font=ImageFont.load_default(size=19), fill=accent)
    for index, frame in enumerate(frames):
        x = margin + (index % 2) * (photo_width + gap)
        y = header + (index // 2) * (photo_height + gap)
        tile = ImageOps.fit(frame.convert("RGB"), (photo_width, photo_height),
                            Image.Resampling.LANCZOS)
        if monochrome:
            tile = ImageOps.grayscale(tile).convert("RGB")
        canvas.paste(tile, (x, y))
    draw.text((margin, height - 45), taken_at.strftime("%Y.%m.%d  %H:%M"),
              fill=text, font=ImageFont.load_default(size=23))
    draw.text((width - margin, height - 45), "RASPBERRY PI PHOTO BOOTH", anchor="ra",
              fill=accent, font=ImageFont.load_default(size=19))
    return canvas


class PhotoStore:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)

    def save(self, frames: list[Image.Image], theme: str) -> str:
        photo_id = uuid4().hex
        photo = compose(frames, theme, datetime.now().astimezone())
        with NamedTemporaryFile(dir=self.directory, delete=False) as temporary:
            pending = Path(temporary.name)
            try:
                photo.save(temporary, "JPEG", quality=92, optimize=True)
                temporary.close()
                os.replace(pending, self.directory / f"{photo_id}.jpg")
            finally:
                pending.unlink(missing_ok=True)
        return photo_id
