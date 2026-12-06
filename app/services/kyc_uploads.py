"""Secure KYC document storage supporting JPEG, PNG, WebP, and passive PDF up to 5 MiB."""

import hashlib
from io import BytesIO
import os
from pathlib import Path
import re
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader

MAX_KYC_BYTES = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "application/pdf"}
IMAGE_FORMATS = {
    "JPEG": ("jpg", "image/jpeg"),
    "PNG": ("png", "image/png"),
    "WEBP": ("jpg", "image/jpeg"),
}


def kyc_dir() -> Path:
    configured = os.getenv("KYC_UPLOAD_DIR")
    return (
        Path(configured)
        if configured
        else Path(__file__).resolve().parents[2] / "Resource" / "kyc_documents"
    )


def _validate_passive_pdf(data: bytes) -> None:
    if not data.startswith(b"%PDF-"):
        raise HTTPException(422, "Tệp PDF không hợp lệ.")
    try:
        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted or not 1 <= len(reader.pages) <= 20:
            raise ValueError("Encrypted or out-of-range page count")
        root = reader.trailer["/Root"]
        if any(k in root for k in ("/OpenAction", "/AA", "/Names", "/AcroForm")):
            raise ValueError("Interactive PDF root catalog rejected")
        if any("/AA" in page or "/Annots" in page for page in reader.pages):
            raise ValueError("Interactive PDF page elements rejected")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            422, "Tệp PDF không hợp lệ, bị mã hóa, chứa script/biểu mẫu hoặc vượt quá 20 trang."
        ) from exc


def save_kyc_file(
    data: bytes, original_filename: str | None, content_type: str | None
) -> tuple[str, str, int, str]:
    if not data:
        raise HTTPException(422, "Tệp hồ sơ tải lên đang rỗng.")
    if len(data) > MAX_KYC_BYTES:
        raise HTTPException(413, "Mỗi tệp hồ sơ không được vượt quá 5 MiB.")

    ext = Path(original_filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            422, "Chỉ chấp nhận tệp định dạng .jpg, .jpeg, .png, .webp hoặc .pdf."
        )

    norm_mime = (content_type or "").split(";")[0].strip().lower()
    if norm_mime == "image/jpg":
        norm_mime = "image/jpeg"
    if norm_mime and norm_mime not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            422, "Loại MIME tệp không hợp lệ (chỉ hỗ trợ JPEG, PNG, WebP, PDF)."
        )

    if ext == ".pdf" or norm_mime == "application/pdf":
        if ext != ".pdf":
            raise HTTPException(422, "Tệp PDF không hợp lệ.")
        _validate_passive_pdf(data)
        stored_name = f"{uuid4().hex}.pdf"
        resolved_mime = "application/pdf"
        payload = data
    else:
        try:
            with Image.open(BytesIO(data)) as image:
                if image.format not in IMAGE_FORMATS or image.width * image.height > 20_000_000:
                    raise HTTPException(
                        422, "Chỉ nhận ảnh JPEG, PNG hoặc WebP tối đa 20 megapixel."
                    )
                image.verify()
            with Image.open(BytesIO(data)) as image:
                fmt = image.format or "JPEG"
                has_alpha = image.mode in ("RGBA", "LA", "P")
                if fmt == "PNG" or (fmt == "WEBP" and has_alpha):
                    target_ext, resolved_mime = "png", "image/png"
                    output = BytesIO()
                    converted = image.convert("RGBA" if has_alpha else "RGB")
                    converted.save(output, format="PNG", optimize=True)
                else:
                    target_ext, resolved_mime = "jpg", "image/jpeg"
                    output = BytesIO()
                    if has_alpha:
                        rgba = image.convert("RGBA")
                        canvas = Image.new("RGB", rgba.size, (255, 255, 255))
                        canvas.paste(rgba, mask=rgba.split()[3])
                        canvas.save(output, format="JPEG", quality=88)
                    else:
                        image.convert("RGB").save(output, format="JPEG", quality=88)
                payload = output.getvalue()
                stored_name = f"{uuid4().hex}.{target_ext}"
        except HTTPException:
            raise
        except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise HTTPException(422, "Tệp ảnh hồ sơ không hợp lệ.") from exc

    if len(payload) > MAX_KYC_BYTES:
        raise HTTPException(413, "Ảnh sau chuẩn hóa vượt quá 5 MiB.")

    digest = hashlib.sha256(payload).hexdigest()
    folder = kyc_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / stored_name).write_bytes(payload)
    return stored_name, resolved_mime, len(payload), digest


def kyc_file_path(filename: str) -> Path:
    if not filename or not re.fullmatch(r"[a-f0-9]{32}\.(?:jpg|png|pdf)", filename):
        raise HTTPException(404, "Tên tệp hồ sơ không hợp lệ.")
    path = kyc_dir() / filename
    if not path.is_file():
        raise HTTPException(404, "Không tìm thấy tệp hồ sơ.")
    return path
