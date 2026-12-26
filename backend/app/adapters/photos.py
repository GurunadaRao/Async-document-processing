"""Re-encodes a photo, which drops its location and every other piece of metadata."""

import io

from PIL import Image, ImageOps, UnidentifiedImageError

from app.domain.errors import UnsupportedPhoto

MAX_PIXELS = 40_000_000  # a small file can unpack to an enormous image
_FORMATS = ("JPEG", "PNG", "WEBP")


def clean_photo(content: bytes) -> bytes:
    """A JPEG of the same picture, turned the right way up. Raises UnsupportedPhoto."""
    try:
        with Image.open(io.BytesIO(content), formats=_FORMATS) as image:
            if image.width * image.height > MAX_PIXELS:
                raise UnsupportedPhoto
            upright = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise UnsupportedPhoto from exc
    clean = Image.new("RGB", upright.size)  # carries no information from the original file
    clean.paste(upright)
    out = io.BytesIO()
    clean.save(out, "JPEG", quality=85)
    return out.getvalue()
