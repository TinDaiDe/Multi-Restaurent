"""Private delivery evidence: validated images, randomized names, authorized reads."""
from io import BytesIO
import os
from pathlib import Path
import re
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError

MAX_BYTES = 5 * 1024 * 1024
FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}


def proof_dir():
    configured = os.getenv("DELIVERY_PROOF_DIR")
    return Path(configured) if configured else Path(__file__).resolve().parents[2] / "Resource" / "delivery_proofs"


def save_proof(data):
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Ảnh giao hàng tối đa 5 MiB.")
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format not in FORMATS or image.width * image.height > 20_000_000:
                raise HTTPException(422, "Chỉ nhận ảnh JPEG/PNG/WebP tối đa 20 megapixel.")
            image.verify()
        with Image.open(BytesIO(data)) as image:
            # Re-encode to remove metadata and reject non-image payloads.
            output = BytesIO()
            image.convert("RGB").save(output, format="JPEG", quality=85)
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "File ảnh giao hàng không hợp lệ.") from exc
    folder = proof_dir()
    folder.mkdir(parents=True, exist_ok=True)
    name = uuid4().hex + ".jpg"
    (folder / name).write_bytes(output.getvalue())
    return name


def proof_path(name):
    if not name or not re.fullmatch(r"[a-f0-9]{32}\.jpg", name):
        raise HTTPException(404, "Không có ảnh giao hàng hợp lệ.")
    path = proof_dir() / name
    if not path.is_file():
        raise HTTPException(404, "Không tìm thấy file ảnh giao hàng.")
    return path


def discard(name):
    if name and re.fullmatch(r"[a-f0-9]{32}\.jpg", name):
        (proof_dir() / name).unlink(missing_ok=True)


def upload_dir():
    configured = os.getenv("UPLOAD_DIR")
    return Path(configured) if configured else Path(__file__).resolve().parents[2] / "Resource" / "uploads"


def save_upload(data: bytes) -> tuple[str, int]:
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Tệp tải lên tối đa 5 MiB.")
    if not data:
        raise HTTPException(422, "Tệp tải lên đang rỗng.")
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format not in FORMATS or image.width * image.height > 20_000_000:
                raise HTTPException(422, "Chỉ nhận ảnh JPEG/PNG/WebP tối đa 20 megapixel.")
            image.verify()
        with Image.open(BytesIO(data)) as image:
            output = BytesIO()
            image.convert("RGB").save(output, format="JPEG", quality=85)
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "Tệp hình ảnh tải lên không hợp lệ.") from exc
    folder = upload_dir()
    folder.mkdir(parents=True, exist_ok=True)
    name = uuid4().hex + ".jpg"
    encoded = output.getvalue()
    (folder / name).write_bytes(encoded)
    return name, len(encoded)


def upload_path(name: str) -> Path:
    if not name or not re.fullmatch(r"[a-f0-9]{32}\.jpg", name):
        raise HTTPException(404, "Tên tệp không hợp lệ.")
    path = upload_dir() / name
    if not path.is_file():
        raise HTTPException(404, "Không tìm thấy tệp tải lên.")
    return path
