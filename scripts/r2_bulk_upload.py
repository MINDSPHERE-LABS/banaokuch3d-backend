"""
Cloudflare R2 Bulk Image Uploader for Banaokuch3D
Uploads images folder-wise (e.g. BK3D-001/image-name.webp) with correct MIME types.

Usage:
    # 1. Upload a directory containing SKU subfolders (e.g. logos/BK3D-001/photo.webp):
    python scripts/r2_bulk_upload.py "C:\\path\\to\\posters"

    # 2. Upload images in a folder into a specific SKU folder:
    python scripts/r2_bulk_upload.py "C:\\path\\to\\logo_images" --folder BK3D-001
"""

import os
import sys
import re
import argparse
from pathlib import Path
from dotenv import load_dotenv

# Load .env from backend root
BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")

try:
    import boto3
    from botocore.exceptions import ClientError
except ImportError:
    print("[ERROR] boto3 is required. Please install it using: pip install boto3")
    sys.exit(1)

ACCOUNT_ID = os.getenv("R2_ACCOUNT_ID", "").strip()
ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID", "").strip()
SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY", "").strip()
BUCKET_NAME = os.getenv("R2_BUCKET_NAME", "banaokuch3d-storage").strip()
PUBLIC_DOMAIN = os.getenv("R2_PUBLIC_DOMAIN", "").strip().rstrip("/")

MIME_TYPES = {
    ".webp": "image/webp",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".avif": "image/avif",
    ".gif": "image/gif",
    ".svg": "image/svg+xml"
}

def clean_name(name: str) -> str:
    cleaned = re.sub(r'[\s_]+', '-', name.strip())
    cleaned = re.sub(r'[^a-zA-Z0-9\-\.]', '', cleaned).strip('-')
    return cleaned or "image"

def get_r2_client():
    if not (ACCOUNT_ID and ACCESS_KEY_ID and SECRET_ACCESS_KEY):
        print("\n[ERROR] Missing R2 credentials in .env file!")
        print("Please ensure the following are set in banaokuch3d-backend/.env:")
        print("  - R2_ACCOUNT_ID")
        print("  - R2_ACCESS_KEY_ID")
        print("  - R2_SECRET_ACCESS_KEY")
        print("  - R2_BUCKET_NAME")
        print("  - R2_PUBLIC_DOMAIN\n")
        sys.exit(1)

    endpoint_url = f"https://{ACCOUNT_ID}.r2.cloudflarestorage.com"
    return boto3.client(
        service_name="s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=ACCESS_KEY_ID,
        aws_secret_access_key=SECRET_ACCESS_KEY,
        region_name="auto"
    )

def upload_file_to_r2(client, local_path: Path, object_key: str):
    ext = local_path.suffix.lower()
    content_type = MIME_TYPES.get(ext, "image/jpeg")

    with open(local_path, "rb") as f:
        data = f.read()

    client.put_object(
        Bucket=BUCKET_NAME,
        Key=object_key,
        Body=data,
        ContentType=content_type
    )

    public_url = f"{PUBLIC_DOMAIN}/{object_key}" if PUBLIC_DOMAIN else object_key
    return public_url

def main():
    parser = argparse.ArgumentParser(description="Upload images to Cloudflare R2 folder-wise")
    parser.add_argument("path", help="Local directory or file to upload")
    parser.add_argument("--folder", help="Target folder in R2 (e.g. BK3D-001). If omitted, subfolder names are used.", default=None)
    args = parser.parse_args()

    local_path = Path(args.path).resolve()
    if not local_path.exists():
        print(f"[ERROR] Path does not exist: {local_path}")
        sys.exit(1)

    client = get_r2_client()
    print(f"Connecting to Cloudflare R2 bucket: {BUCKET_NAME}")
    if PUBLIC_DOMAIN:
        print(f"Public CDN Base: {PUBLIC_DOMAIN}")

    files_to_upload = []
    if local_path.is_file():
        files_to_upload.append(local_path)
    else:
        for p in local_path.rglob("*"):
            if p.is_file() and p.suffix.lower() in MIME_TYPES:
                files_to_upload.append(p)

    if not files_to_upload:
        print(f"[WARN] No image files found in {local_path}")
        return

    print(f"\nFound {len(files_to_upload)} image(s) to upload.\n" + "=" * 60)

    uploaded_urls = []
    for file_path in files_to_upload:
        ext = file_path.suffix.lower()
        base_clean = clean_name(file_path.stem)
        filename = f"{base_clean}{ext}"

        if args.folder:
            target_folder = clean_name(args.folder)
        else:
            if local_path.is_dir():
                rel = file_path.relative_to(local_path)
                if len(rel.parts) > 1:
                    target_folder = clean_name(rel.parts[0])
                else:
                    target_folder = "products"
            else:
                target_folder = "products"

        object_key = f"{target_folder}/{filename}"

        try:
            url = upload_file_to_r2(client, file_path, object_key)
            print(f"[SUCCESS] {file_path.name} -> {url}")
            uploaded_urls.append(url)
        except Exception as e:
            print(f"[FAILED] {file_path.name} ({object_key}): {e}")

    print("=" * 60)
    print(f"Successfully uploaded {len(uploaded_urls)} / {len(files_to_upload)} files to Cloudflare R2!\n")

if __name__ == "__main__":
    main()
