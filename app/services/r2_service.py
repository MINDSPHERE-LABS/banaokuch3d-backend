import os
import io
import uuid
import logging
from typing import Optional, Tuple
from dotenv import load_dotenv

# Ensure environment variables are loaded
load_dotenv()

logger = logging.getLogger("banaokuch3d.r2")

try:
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError
    BOTO3_AVAILABLE = True
except ImportError:
    BOTO3_AVAILABLE = False
    logger.warning("[R2 WARNING] 'boto3' package is not installed. Run 'pip install boto3' to enable Cloudflare R2 uploads.")

class CloudflareR2Service:
    def __init__(self):
        self._s3_client = None

    @property
    def account_id(self) -> str:
        acc = os.getenv("R2_ACCOUNT_ID", "").strip().strip('"\'')
        acc = acc.replace("https://", "").replace("http://", "")
        if ".r2.cloudflarestorage.com" in acc:
            acc = acc.split(".r2.cloudflarestorage.com")[0]
        return acc.strip("/")

    @property
    def access_key_id(self) -> str:
        return os.getenv("R2_ACCESS_KEY_ID", "").strip().strip('"\'')

    @property
    def secret_access_key(self) -> str:
        return os.getenv("R2_SECRET_ACCESS_KEY", "").strip().strip('"\'')

    @property
    def bucket_name(self) -> str:
        return os.getenv("R2_BUCKET_NAME", "banaokuch3d-storage").strip().strip('"\'')

    @property
    def public_domain(self) -> str:
        domain = os.getenv("R2_PUBLIC_DOMAIN", "").strip().strip('"\'').rstrip("/")
        if domain and not domain.startswith("http://") and not domain.startswith("https://"):
            domain = f"https://{domain}"
        return domain

    @property
    def key_prefix(self) -> str:
        explicit = os.getenv("R2_KEY_PREFIX", "").strip().strip('"\'').strip("/")
        if explicit:
            return explicit
        if self.bucket_name in ("makewithmojo-images", "printokiyo-storage"):
            return "banaokuch3d"
        return ""

    def is_configured(self) -> bool:
        load_dotenv()

        if not BOTO3_AVAILABLE:
            logger.warning("[R2 CHECK FAILED] 'boto3' library is missing. Install with: pip install boto3")
            return False

        has_acc = bool(self.account_id)
        has_key = bool(self.access_key_id)
        has_secret = bool(self.secret_access_key)
        has_domain = bool(self.public_domain)

        if not (has_acc and has_key and has_secret and has_domain):
            missing = []
            if not has_acc: missing.append("R2_ACCOUNT_ID")
            if not has_key: missing.append("R2_ACCESS_KEY_ID")
            if not has_secret: missing.append("R2_SECRET_ACCESS_KEY")
            if not has_domain: missing.append("R2_PUBLIC_DOMAIN")
            logger.warning(f"[R2 CHECK FAILED] Missing environment variables in server .env: {', '.join(missing)}")
            return False

        return True

    def get_client(self):
        if not self.is_configured():
            return None

        if not self._s3_client:
            endpoint_url = f"https://{self.account_id}.r2.cloudflarestorage.com"
            logger.info(f"[R2 SERVICE] Initializing S3 client for R2 endpoint: {endpoint_url}")
            self._s3_client = boto3.client(
                service_name='s3',
                endpoint_url=endpoint_url,
                aws_access_key_id=self.access_key_id,
                aws_secret_access_key=self.secret_access_key,
                region_name='auto'
            )
        return self._s3_client

    def upload_file_with_details(
        self,
        file_bytes: bytes,
        original_filename: str,
        content_type: str,
        folder: Optional[str] = None
    ) -> tuple:
        """Returns (public_url, error_message)"""
        if not self.is_configured():
            missing = []
            if not self.account_id: missing.append("R2_ACCOUNT_ID")
            if not self.access_key_id: missing.append("R2_ACCESS_KEY_ID")
            if not self.secret_access_key: missing.append("R2_SECRET_ACCESS_KEY")
            if not self.public_domain: missing.append("R2_PUBLIC_DOMAIN")
            return None, f"R2 is not configured. Missing: {', '.join(missing)}"

        import re

        ext = os.path.splitext(original_filename)[1].lower()
        if not ext or len(ext) > 10:
            ext = ".webp" if "webp" in (content_type or "") else ".jpg"

        mime_map = {
            '.webp': 'image/webp',
            '.jpg': 'image/jpeg',
            '.jpeg': 'image/jpeg',
            '.png': 'image/png',
            '.avif': 'image/avif',
            '.gif': 'image/gif',
            '.svg': 'image/svg+xml',
            '.mp4': 'video/mp4',
            '.webm': 'video/webm',
            '.mov': 'video/quicktime',
            '.m4v': 'video/x-m4v',
            '.ogg': 'video/ogg',
        }
        resolved_content_type = mime_map.get(ext, content_type or 'image/jpeg')

        clean_folder = ""
        if folder:
            clean_folder = re.sub(r'[\s_]+', '-', folder.strip())
            clean_folder = re.sub(r'[^a-zA-Z0-9\-]', '', clean_folder).strip('-')

        if not clean_folder:
            clean_folder = "products"

        raw_name = os.path.basename(original_filename)
        base_name = os.path.splitext(raw_name)[0]
        clean_base = re.sub(r'[\s_]+', '-', base_name)
        clean_base = re.sub(r'[^a-zA-Z0-9\-\.]', '', clean_base).strip('-')
        if not clean_base:
            clean_base = "media"

        clean_filename = f"{uuid.uuid4().hex[:8]}_{clean_base}{ext}"
        prefix = self.key_prefix
        object_key = f"{prefix}/{clean_folder}/{clean_filename}" if prefix else f"{clean_folder}/{clean_filename}"

        try:
            client = self.get_client()
            if not client:
                return None, "Failed to initialize R2 S3 client"

            client.put_object(
                Bucket=self.bucket_name,
                Key=object_key,
                Body=file_bytes,
                ContentType=resolved_content_type,
                CacheControl="public, max-age=31536000, immutable"
            )
            public_url = f"{self.public_domain}/{object_key}"
            logger.info(f"[R2 UPLOAD SUCCESS] Image uploaded to R2 CDN: {public_url}")
            return public_url, None
        except Exception as e:
            err_msg = str(e)
            logger.error(f"[R2 UPLOAD ERROR] Failed to upload object to R2: {err_msg}")
            return None, err_msg

    def upload_file(
        self,
        file_bytes: bytes,
        original_filename: str,
        content_type: str,
        folder: Optional[str] = None
    ) -> Optional[str]:
        url, _ = self.upload_file_with_details(file_bytes, original_filename, content_type, folder=folder)
        return url

def convert_png_jpg_to_webp(
    contents: bytes,
    filename: str,
    mime_type: str,
    max_dim: int = 1800,
    quality: int = 86
) -> Tuple[bytes, str, str]:
    """Convert PNG/JPG/JPEG bytes to WebP; leave GIF, WebP, AVIF, and videos untouched."""
    lower_name = (filename or "").lower()
    clean_mime = (mime_type or "").split(";")[0].strip().lower()
    is_target = lower_name.endswith((".png", ".jpg", ".jpeg")) or clean_mime in (
        "image/png",
        "image/jpeg",
        "image/jpg",
    )
    if not is_target:
        return contents, filename, mime_type

    try:
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(contents)) as pil_img:
            pil_img = ImageOps.exif_transpose(pil_img)
            has_alpha = (
                pil_img.mode in ("RGBA", "LA")
                or (pil_img.mode == "P" and "transparency" in pil_img.info)
            )
            target_mode = "RGBA" if has_alpha else "RGB"
            if pil_img.mode != target_mode:
                pil_img = pil_img.convert(target_mode)
            if max(pil_img.size) > max_dim:
                pil_img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            pil_img.save(buf, format="WEBP", quality=quality, method=6)
            base_stem = os.path.splitext(os.path.basename(filename or "image"))[0] or "image"
            return buf.getvalue(), f"{base_stem}.webp", "image/webp"
    except Exception as exc:
        logger.warning(f"[WEBP CONVERSION SKIPPED] {filename}: {exc}")
        return contents, filename, mime_type

r2_service = CloudflareR2Service()
