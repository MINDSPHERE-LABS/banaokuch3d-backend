"""
Migrate inline Base64 images/videos/GIFs in MongoDB Atlas (`products` and `reviews`)
to Cloudflare R2 (`makewithmojo-images` under prefix `banaokuch3d/`).

Run from `banaokuch3d-backend/`:
    python scripts/migrate_base64_to_r2.py
"""

import asyncio
import base64
import hashlib
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))
load_dotenv(BACKEND_DIR / ".env")

from app.database import connect_to_mongo, close_mongo_connection, get_database
from app.services.r2_service import r2_service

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


def upload_data_uri_to_r2(data_uri: str, folder: str, name_hint: str, cache: dict) -> str:
    if not isinstance(data_uri, str) or not data_uri.startswith("data:"):
        return data_uri

    digest = hashlib.sha256(data_uri.encode("utf-8")).hexdigest()
    if digest in cache:
        return cache[digest]

    match = DATA_URI_RE.match(data_uri.strip())
    if not match:
        return data_uri

    mime_type = match.group(1).lower().strip()
    b64_payload = match.group(2).strip()
    ext = EXT_BY_MIME.get(mime_type)
    if not ext:
        return data_uri

    raw_bytes = base64.b64decode(b64_payload)
    filename = f"{name_hint}{ext}"
    url, err = r2_service.upload_file_with_details(raw_bytes, filename, mime_type, folder=folder)
    if err or not url:
        raise RuntimeError(f"R2 upload failed for {folder}/{filename}: {err}")

    cache[digest] = url
    return url


async def migrate():
    if not r2_service.is_configured():
        print("[ERROR] R2 is not configured in .env")
        sys.exit(1)

    await connect_to_mongo()
    db = get_database()
    if db is None:
        print("[ERROR] Could not connect to MongoDB")
        sys.exit(1)

    dedup_cache: dict = {}
    saved_bytes = 0

    try:
        # 1. Migrate Products
        products = await db.products.find({}).to_list(length=1000)
        print(f"Found {len(products)} product(s) in MongoDB.")
        migrated_products = 0

        for prod in products:
            pid = prod["_id"]
            folder = (prod.get("SKU") or prod.get("sku") or prod.get("slug") or str(pid)).strip()
            updates = {}

            thumb = prod.get("thumbnail")
            if isinstance(thumb, str) and thumb.startswith("data:"):
                new_thumb = upload_data_uri_to_r2(thumb, folder, "thumb", dedup_cache)
                if new_thumb != thumb:
                    saved_bytes += len(thumb)
                    updates["thumbnail"] = new_thumb

            gallery = prod.get("gallery")
            if isinstance(gallery, list) and gallery:
                new_gallery = []
                gallery_changed = False
                for idx, item in enumerate(gallery):
                    if isinstance(item, str) and item.startswith("data:"):
                        new_url = upload_data_uri_to_r2(item, folder, f"gallery-{idx + 1}", dedup_cache)
                        if new_url != item:
                            saved_bytes += len(item)
                            gallery_changed = True
                        new_gallery.append(new_url)
                    else:
                        new_gallery.append(item)
                if gallery_changed:
                    updates["gallery"] = new_gallery

            videos = prod.get("videos")
            if isinstance(videos, list) and videos:
                new_videos = []
                videos_changed = False
                for idx, item in enumerate(videos):
                    if isinstance(item, str) and item.startswith("data:"):
                        new_url = upload_data_uri_to_r2(item, folder, f"video-{idx + 1}", dedup_cache)
                        if new_url != item:
                            saved_bytes += len(item)
                            videos_changed = True
                        new_videos.append(new_url)
                    else:
                        new_videos.append(item)
                if videos_changed:
                    updates["videos"] = new_videos

            if updates:
                await db.products.update_one({"_id": pid}, {"$set": updates})
                migrated_products += 1
                print(f"[PRODUCT MIGRATED] {prod.get('title')} -> {list(updates.keys())}")

        # 2. Migrate DM Reviews
        reviews = await db.reviews.find({}).to_list(length=500)
        print(f"Found {len(reviews)} DM review(s) in MongoDB.")
        migrated_reviews = 0

        for rev in reviews:
            rid = rev["_id"]
            img = rev.get("image")
            if isinstance(img, str) and img.startswith("data:"):
                new_img = upload_data_uri_to_r2(img, "reviews", f"review-{str(rid)[-6:]}", dedup_cache)
                if new_img != img:
                    saved_bytes += len(img)
                    await db.reviews.update_one({"_id": rid}, {"$set": {"image": new_img}})
                    migrated_reviews += 1
                    print(f"[REVIEW MIGRATED] {rev.get('name')} -> {new_img}")

        print(
            f"\nDone! Migrated {migrated_products} product(s) and {migrated_reviews} review(s). "
            f"Unique assets uploaded: {len(dedup_cache)}. "
            f"Inline Base64 removed from MongoDB: {saved_bytes / (1024 * 1024):.2f} MB."
        )
    finally:
        await close_mongo_connection()


if __name__ == "__main__":
    asyncio.run(migrate())
