import asyncio
import base64
import hashlib
import logging
import mimetypes
import re
import urllib.request
from urllib.parse import urlparse

from app.database import get_database
from app.services.r2_service import r2_service, convert_png_jpg_to_webp

logger = logging.getLogger("banaokuch3d.r2_migration")

LEGACY_MVM_PREFIX = "https://pub-bd51de63c16e43d489f8830fc6acff15.r2.dev/"
DATA_URI_RE = re.compile(r"^data:([a-zA-Z0-9.+/-]+);base64,(.+)$", re.DOTALL)

EXT_BY_MIME = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/avif": ".avif",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "video/x-m4v": ".m4v",
    "video/ogg": ".ogg",
}


def _transfer_one_sync(src: str, folder: str, name_hint: str, cache: dict) -> str:
    if not isinstance(src, str) or not src.strip():
        return src
    clean = src.strip()
    cache_key = hashlib.sha256(clean.encode("utf-8")).hexdigest()
    if cache_key in cache:
        return cache[cache_key]

    raw_bytes = None
    mime_type = "image/jpeg"
    filename = f"{name_hint}.jpg"

    if clean.startswith("data:"):
        m = DATA_URI_RE.match(clean)
        if not m:
            return src
        mime_type = m.group(1).lower().strip()
        ext = EXT_BY_MIME.get(mime_type)
        if not ext:
            return src
        raw_bytes = base64.b64decode(m.group(2).strip())
        filename = f"{name_hint}{ext}"
    elif clean.startswith(LEGACY_MVM_PREFIX) and r2_service.public_domain.rstrip("/") != LEGACY_MVM_PREFIX.rstrip("/"):
        req = urllib.request.Request(clean, headers={"User-Agent": "Banaokuch3D-Migrator/1.0"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw_bytes = resp.read()
            hdr_mime = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        path_name = urlparse(clean).path.rsplit("/", 1)[-1] or f"{name_hint}.jpg"
        guessed_mime, _ = mimetypes.guess_type(path_name)
        mime_type = hdr_mime if hdr_mime and hdr_mime != "application/octet-stream" else (guessed_mime or "image/jpeg")
        # Strip old 8-char hash prefix if present so r2_service adds a clean unique hash
        filename = re.sub(r"^[0-9a-f]{8}_", "", path_name) or f"{name_hint}.jpg"
    else:
        return src

    raw_bytes, filename, mime_type = convert_png_jpg_to_webp(raw_bytes, filename, mime_type)
    new_url, err = r2_service.upload_file_with_details(raw_bytes, filename, mime_type, folder=folder)
    if err or not new_url:
        raise RuntimeError(f"R2 transfer failed for {folder}/{filename}: {err}")
    cache[cache_key] = new_url
    return new_url


async def _transfer_one(src: str, folder: str, name_hint: str, cache: dict) -> str:
    return await asyncio.to_thread(_transfer_one_sync, src, folder, name_hint, cache)


def _needs_migration(val: object) -> bool:
    if not isinstance(val, str):
        return False
    if val.startswith("data:"):
        return True
    return (
        val.startswith(LEGACY_MVM_PREFIX)
        and r2_service.public_domain.rstrip("/") != LEGACY_MVM_PREFIX.rstrip("/")
    )


async def migrate_legacy_media_to_active_r2() -> dict:
    if not r2_service.is_configured():
        return {"skipped": True, "reason": "R2 not configured"}

    db = get_database()
    if db is None:
        return {"skipped": True, "reason": "Database not connected"}

    cache: dict = {}
    migrated_products = 0
    migrated_reviews = 0

    products = await db.products.find({}).to_list(length=1000)
    for prod in products:
        pid = prod["_id"]
        folder = (prod.get("SKU") or prod.get("sku") or prod.get("slug") or str(pid)).strip()
        updates = {}

        thumb = prod.get("thumbnail")
        if _needs_migration(thumb):
            new_thumb = await _transfer_one(thumb, folder, "thumb", cache)
            if new_thumb != thumb:
                updates["thumbnail"] = new_thumb

        gallery = prod.get("gallery")
        if isinstance(gallery, list) and any(_needs_migration(g) for g in gallery):
            new_gallery = []
            for idx, item in enumerate(gallery):
                if _needs_migration(item):
                    new_gallery.append(await _transfer_one(item, folder, f"gallery-{idx + 1}", cache))
                else:
                    new_gallery.append(item)
            updates["gallery"] = new_gallery

        videos = prod.get("videos")
        if isinstance(videos, list) and any(_needs_migration(v) for v in videos):
            new_videos = []
            for idx, item in enumerate(videos):
                if _needs_migration(item):
                    new_videos.append(await _transfer_one(item, folder, f"video-{idx + 1}", cache))
                else:
                    new_videos.append(item)
            updates["videos"] = new_videos

        if updates:
            await db.products.update_one({"_id": pid}, {"$set": updates})
            migrated_products += 1

    reviews = await db.reviews.find({}).to_list(length=500)
    for rev in reviews:
        rid = rev["_id"]
        img = rev.get("image")
        if _needs_migration(img):
            new_img = await _transfer_one(img, "reviews", f"review-{str(rid)[-6:]}", cache)
            if new_img != img:
                await db.reviews.update_one({"_id": rid}, {"$set": {"image": new_img}})
                migrated_reviews += 1

    if migrated_products or migrated_reviews:
        logger.info(
            "[R2 MIGRATION] Moved %s product(s) and %s review(s) (%s unique assets) into bucket '%s'",
            migrated_products,
            migrated_reviews,
            len(cache),
            r2_service.bucket_name,
        )

    return {
        "bucket": r2_service.bucket_name,
        "public_domain": r2_service.public_domain,
        "migrated_products": migrated_products,
        "migrated_reviews": migrated_reviews,
        "unique_assets": len(cache),
    }


async def run_startup_r2_migration() -> None:
    try:
        await migrate_legacy_media_to_active_r2()
    except Exception as exc:
        logger.warning(f"[R2 MIGRATION] Startup transfer skipped/failed: {exc}")
