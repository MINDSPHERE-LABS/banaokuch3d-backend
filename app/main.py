from fastapi import FastAPI, HTTPException, status, Query, File, UploadFile, Depends, Header, Request, BackgroundTasks, Form, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from typing import List, Optional, Dict, Any
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime
import os
import time
import shutil
import base64
import asyncio
import sys
import logging
import secrets
from pydantic import BaseModel

# --- Windows asyncio Proactor WinError 10054 Fix ---
# Silences benign WinError 10054 when browser closes/refreshes an active connection on Windows
if sys.platform == "win32":
    try:
        from asyncio.proactor_events import _ProactorBasePipeTransport
        _orig_call_connection_lost = _ProactorBasePipeTransport._call_connection_lost

        def _silent_call_connection_lost(self, exc):
            try:
                _orig_call_connection_lost(self, exc)
            except (ConnectionResetError, ConnectionAbortedError):
                pass
            except OSError as e:
                if getattr(e, "winerror", None) in (10054, 10053, 10038):
                    pass
                else:
                    raise

        _ProactorBasePipeTransport._call_connection_lost = _silent_call_connection_lost
    except Exception:
        pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("banaokuch3d")

from app.database import connect_to_mongo, close_mongo_connection
from app.models import (
    Product, ProductCreate, ProductUpdate,
    UserRegister, UserLogin, UserOut, CartItemInput, CartMergeInput, UserDevLogin,
    UserOTPSend, UserOTPVerify, OrderCreateInput, UserProfileUpdate,
    PaymentOrderCreateInput, PaymentVerifyInput,
    PaymentLinkCreateInput, PaymentLinkVerifyInput,
    OrderStatusUpdateInput, AdminLoginInput,
    StoreSettings, ReviewCreate, ProductReviewCreate
)
from app import crud
from app.auth import auth_service
from app.auth.routes import router as auth_router
from app.services.razorpay_service import razorpay_service
from app.services.whatsapp_service import whatsapp_service
from app.services.r2_service import r2_service, BOTO3_AVAILABLE, convert_png_jpg_to_webp
from app.services.r2_migration import migrate_legacy_media_to_active_r2, run_startup_r2_migration
from app.services.email_service import email_service

from app.auth.rate_limiter import rate_limiter, get_client_ip

ENVIRONMENT = os.getenv("ENVIRONMENT", "production").lower()
is_prod = ENVIRONMENT == "production"
enable_docs = os.getenv("ENABLE_DOCS", "false").lower() in ("true", "1", "yes")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Security configuration audit
    from app.config import settings
    settings.validate_production_config()

    # Connect to MongoDB and seed initial admin user if not present
    await connect_to_mongo()
    await crud.seed_initial_admin_user()
    if r2_service.is_configured():
        asyncio.create_task(run_startup_r2_migration())
    yield
    # Shutdown: Close Connection
    await close_mongo_connection()

app = FastAPI(
    title="Banaokuch3D API",
    description="Backend API for Banaokuch3D — Physical 3D Printed Logos & Custom 3D Signage Storefront",
    version="1.0.0",
    lifespan=lifespan,
    # In production, documentation routes are disabled by default unless ENABLE_DOCS=true
    docs_url="/docs" if (not is_prod or enable_docs) else None,
    redoc_url="/redoc" if (not is_prod or enable_docs) else None,
    openapi_url="/openapi.json" if (not is_prod or enable_docs) else None,
)

# --- CORS & Security Configurations ---
ALLOWED_ORIGINS_ENV = os.getenv("ALLOWED_ORIGINS", "")
env_origins = [origin.strip() for origin in ALLOWED_ORIGINS_ENV.split(",") if origin.strip()]

TRUSTED_ORIGINS = [
    "https://banaokuch3d.in",
    "https://www.banaokuch3d.in",
    "https://admin.banaokuch3d.in",
    "https://banaokuch3d.com",
    "https://www.banaokuch3d.com",
    "https://banaokuch3d-frontend.onrender.com",
    "https://banaokuch3d-backend.onrender.com",
    "https://banaokuch3d-admin.onrender.com",
]

if not is_prod:
    TRUSTED_ORIGINS.extend([
        "http://localhost:5173",
        "http://localhost:5174",
        "http://localhost:3000",
        "http://localhost:8080",
        "http://localhost:8000",
        "http://localhost:5500",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:8080",
        "http://127.0.0.1:8000",
        "http://127.0.0.1:5500",
    ])

ALLOWED_ORIGINS = list(dict.fromkeys(TRUSTED_ORIGINS + env_origins))

from fastapi.middleware.gzip import GZipMiddleware

# Compress all responses larger than 500 bytes (reduces JSON bandwidth by ~85%)
app.add_middleware(GZipMiddleware, minimum_size=500)

# --- HTTP Security Headers Middleware ---
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    if request.method == "OPTIONS":
        return await call_next(request)
    response = await call_next(request)
    
    # 1. Prevent Clickjacking Attacks
    response.headers["X-Frame-Options"] = "DENY"
    
    # 2. Prevent MIME Sniffing Attacks
    response.headers["X-Content-Type-Options"] = "nosniff"
    
    # 3. Enable Browser XSS Protection Filter
    response.headers["X-XSS-Protection"] = "1; mode=block"
    
    # 4. Strict Transport Security (HSTS - Enforce HTTPS)
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains; preload"
    
    # 5. Referrer Policy Privacy Control
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

    # 6. Content Security Policy (For API endpoints & docs)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "img-src 'self' data: https: blob:; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com data:; "
        "connect-src 'self' https:; "
        "frame-ancestors 'none';"
    )

    # 7. Permissions Policy (Disables unwanted device access)
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"

    return response

# CORS Middleware (strict origin list in production; also permits private LAN IPs in development for mobile testing)
DEV_LAN_ORIGIN_REGEX = (
    r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)(:\d+)?$"
    if not is_prod
    else None
)
app.add_middleware(GZipMiddleware, minimum_size=500)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=DEV_LAN_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH", "HEAD"],
    allow_headers=["*"],
)

from fastapi.responses import FileResponse, Response

# Environment-agnostic images directory routing
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_PUBLIC_DIR = os.path.join(os.path.dirname(BASE_DIR), "banaokuch3d-frontend", "public")
FRONTEND_IMAGES_DIR = os.path.join(FRONTEND_PUBLIC_DIR, "images")

if os.path.exists(FRONTEND_IMAGES_DIR):
    IMAGES_DIR = FRONTEND_IMAGES_DIR
    UPLOAD_DIR = os.path.join(FRONTEND_IMAGES_DIR, "products")
elif os.path.exists(os.path.join(BASE_DIR, "images")):
    IMAGES_DIR = os.path.join(BASE_DIR, "images")
    UPLOAD_DIR = os.path.join(IMAGES_DIR, "products")
else:
    IMAGES_DIR = os.path.join(BASE_DIR, "public", "images")
    UPLOAD_DIR = os.path.join(IMAGES_DIR, "products")

# Ensure the upload directories are created on launch
os.makedirs(UPLOAD_DIR, exist_ok=True)

@app.get("/images/products/{filename:path}")
async def get_product_image(filename: str):
    file_path = os.path.join(UPLOAD_DIR, filename)
    if os.path.exists(file_path) and os.path.isfile(file_path):
        return FileResponse(file_path, headers={"Cache-Control": "public, max-age=31536000, immutable"})
    raise HTTPException(status_code=404, detail="Image not found")

app.mount("/images", StaticFiles(directory=IMAGES_DIR), name="images")

@app.get("/cat-{filename:path}")
async def get_frontend_cat_asset(filename: str):
    if os.path.exists(FRONTEND_PUBLIC_DIR):
        file_path = os.path.join(FRONTEND_PUBLIC_DIR, f"cat-{filename}")
        if os.path.exists(file_path) and os.path.isfile(file_path):
            return FileResponse(file_path, headers={"Cache-Control": "public, max-age=31536000, immutable"})
    backend_img = os.path.join(IMAGES_DIR, f"cat-{filename}")
    if os.path.exists(backend_img) and os.path.isfile(backend_img):
        return FileResponse(backend_img, headers={"Cache-Control": "public, max-age=31536000, immutable"})
    raise HTTPException(status_code=404, detail="File not found")

app.include_router(auth_router)

@app.api_route("/health", methods=["GET", "HEAD", "POST", "OPTIONS"])
async def health_check():
    return {"status": "healthy", "service": "banaokuch3d-backend"}

# --- Authentication Dependencies ---
ADMIN_SECRET_KEY = os.getenv("ADMIN_SECRET_KEY", "")

async def get_current_user(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authentication token"
        )
    token = authorization.split(" ")[1]
    user = await crud.get_user_by_session(token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired or is invalid"
        )
    return user


async def get_optional_user(authorization: Optional[str] = Header(None)) -> Optional[dict]:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization.split(" ")[1].strip()
    if not token:
        return None
    return await crud.get_user_by_session(token)


async def resolve_checkout_user_id(current_user: Optional[dict], phone: Optional[str]) -> str:
    if current_user and current_user.get("_id"):
        return str(current_user["_id"])
    digits = "".join(filter(str.isdigit, str(phone or "")))
    if len(digits) >= 10:
        guest_user = await auth_service.get_or_create_user(digits)
        if guest_user and guest_user.get("_id"):
            return str(guest_user["_id"])
    return "guest"

async def get_current_admin_user(
    authorization: Optional[str] = Header(None),
    x_admin_key: Optional[str] = Header(None)
):
    # Only allow x_admin_key if ADMIN_SECRET_KEY is explicitly configured in environment variables
    if x_admin_key and ADMIN_SECRET_KEY and secrets.compare_digest(x_admin_key, ADMIN_SECRET_KEY):
        return {"_id": "admin_system", "role": "admin", "name": "System Admin"}

    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ")[1]
        user = await crud.get_user_by_session(token)
        if user and user.get("role") == "admin":
            return user
        if user:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admin privileges required to perform this action"
            )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing or invalid admin authorization credentials"
    )

@app.get("/api/admin/r2-status")
async def get_r2_status(
    authorization: Optional[str] = Header(None),
    x_admin_key: Optional[str] = Header(None)
):
    current_admin = await get_current_admin_user(authorization, x_admin_key)
    
    is_conf = r2_service.is_configured()
    acc = r2_service.account_id
    key_id = r2_service.access_key_id
    sec_key = r2_service.secret_access_key
    bucket = r2_service.bucket_name
    domain = r2_service.public_domain
    
    diagnostics = {
        "boto3_available": BOTO3_AVAILABLE,
        "is_configured": is_conf,
        "account_id": f"{acc[:4]}...{acc[-4:]}" if len(acc) >= 8 else (acc or "NOT SET"),
        "access_key_id": f"{key_id[:4]}...{key_id[-4:]}" if len(key_id) >= 8 else (key_id or "NOT SET"),
        "secret_access_key_set": bool(sec_key),
        "bucket_name": bucket,
        "public_domain": domain,
        "test_connection": None
    }
    
    if is_conf:
        try:
            client = r2_service.get_client()
            test_key = "r2-healthcheck.txt"
            client.put_object(
                Bucket=bucket,
                Key=test_key,
                Body=b"ok",
                ContentType="text/plain"
            )
            diagnostics["test_connection"] = {
                "status": "SUCCESS",
                "message": f"Successfully wrote to R2 bucket '{bucket}'",
                "test_url": f"{domain}/{test_key}"
            }
        except Exception as e:
            diagnostics["test_connection"] = {
                "status": "FAILED",
                "error": str(e)
            }
            logger.error(f"[R2 STATUS TEST ERROR] {e}")
            
    return diagnostics

@app.post("/api/admin/migrate-r2")
async def trigger_admin_r2_migration(current_admin: dict = Depends(get_current_admin_user)):
    return await migrate_legacy_media_to_active_r2()

@app.post("/api/upload")
async def upload_image(
    request: Request,
    file: UploadFile = File(...),
    folder: Optional[str] = Form(None),
    current_admin: dict = Depends(get_current_admin_user)
):
    client_ip = get_client_ip(request)
    rate_limiter.check_rate_limit(
        identifier=f"upload:{client_ip}",
        max_requests=30,
        window_seconds=60,
        custom_message="Too many upload requests. Please wait 1 minute."
    )
    contents = await file.read()
    filename = file.filename or 'upload.jpg'
    lower_name = filename.lower()
    allowed_exts = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.avif', '.mp4', '.webm', '.mov', '.m4v', '.ogg')
    if not lower_name.endswith(allowed_exts):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Allowed: JPG, PNG, WEBP, GIF, AVIF, MP4, WEBM, MOV."
        )
    mime_type = (file.content_type or '').strip().lower()
    if mime_type in ('image/svg+xml', 'text/html', 'application/javascript', 'text/javascript'):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Executable/scripted file formats are not allowed."
        )
    is_video = mime_type.startswith('video/') or lower_name.endswith(('.mp4', '.webm', '.mov', '.m4v', '.ogg'))
    is_gif = mime_type == 'image/gif' or lower_name.endswith('.gif')
    is_large_media = is_video or is_gif
    max_bytes = (50 * 1024 * 1024) if is_large_media else (15 * 1024 * 1024)
    if len(contents) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File too large. Max allowed is {'50MB' if is_large_media else '15MB'}."
        )
    if not mime_type or mime_type == 'application/octet-stream':
        if lower_name.endswith('.mp4'): mime_type = 'video/mp4'
        elif lower_name.endswith('.webm'): mime_type = 'video/webm'
        elif lower_name.endswith('.mov'): mime_type = 'video/quicktime'
        elif lower_name.endswith('.m4v'): mime_type = 'video/x-m4v'
        elif lower_name.endswith('.ogg'): mime_type = 'video/ogg'
        elif lower_name.endswith('.gif'): mime_type = 'image/gif'
        elif lower_name.endswith('.webp'): mime_type = 'image/webp'
        elif lower_name.endswith('.png'): mime_type = 'image/png'
        else: mime_type = 'image/jpeg'

    # Automatically convert PNG/JPG/JPEG uploads to WebP (keep GIF, WebP, AVIF, and videos untouched)
    if not is_large_media:
        contents, filename, mime_type = convert_png_jpg_to_webp(contents, filename, mime_type)
        lower_name = filename.lower()

    target_folder = folder or request.query_params.get("folder") or "products"
    media_kind = "video" if is_video else ("gif" if is_gif else "image")

    # Try uploading to Cloudflare R2 first
    if r2_service.is_configured():
        r2_url, r2_err = r2_service.upload_file_with_details(contents, filename, mime_type, folder=target_folder)
        if r2_url:
            return {"url": r2_url, "storage": "r2", "media_type": media_kind}
        else:
            logger.error(f"[R2 UPLOAD FAILED] {r2_err}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Cloudflare R2 upload error: {r2_err}"
            )

    # Save videos and GIFs to local static storage when R2 is unconfigured so large files don't bloat MongoDB BSON
    if is_video or is_gif:
        safe_folder = "".join(ch if (ch.isalnum() or ch in ("-", "_")) else "-" for ch in str(target_folder)).strip("-") or "products"
        default_name = "animation.gif" if is_gif else "video.mp4"
        safe_base = "".join(ch if (ch.isalnum() or ch in ("-", "_", ".")) else "_" for ch in os.path.basename(filename)) or default_name
        dest_dir = os.path.join(UPLOAD_DIR, safe_folder)
        os.makedirs(dest_dir, exist_ok=True)
        unique_name = f"{secrets.token_hex(6)}_{safe_base}"
        dest_path = os.path.join(dest_dir, unique_name)
        with open(dest_path, "wb") as out_f:
            out_f.write(contents)
        return {
            "url": f"/images/products/{safe_folder}/{unique_name}",
            "storage": "local",
            "media_type": media_kind
        }

    # If R2 is not configured for images, inform admin why R2 is disabled
    missing_vars = []
    if not r2_service.account_id: missing_vars.append("R2_ACCOUNT_ID")
    if not r2_service.access_key_id: missing_vars.append("R2_ACCESS_KEY_ID")
    if not r2_service.secret_access_key: missing_vars.append("R2_SECRET_ACCESS_KEY")
    if not r2_service.public_domain: missing_vars.append("R2_PUBLIC_DOMAIN")
    
    logger.warning(f"[R2 NOT CONFIGURED] Missing: {', '.join(missing_vars)}. Falling back to base64.")

    # Fallback to base64 if R2 is not configured
    encoded = base64.b64encode(contents).decode('utf-8')
    data_url = f"data:{mime_type};base64,{encoded}"
    return {
        "url": data_url,
        "storage": "base64",
        "media_type": "image",
        "warning": f"R2 not configured. Missing: {', '.join(missing_vars)}"
    }

@app.get("/api/products")
async def list_products(
    response: Response,
    category: Optional[str] = None,
    tag: Optional[str] = None,
    featured: Optional[bool] = None,
    new_arrival: Optional[bool] = None,
    best_seller: Optional[bool] = None,
    search: Optional[str] = None,
    limit: int = Query(default=200, ge=1, le=2000),
    skip: int = Query(default=0, ge=0),
    summary: bool = Query(default=False)
):
    response.headers["Cache-Control"] = "public, max-age=30, stale-while-revalidate=300"
    products = await crud.get_products(
        category=category,
        tag=tag,
        featured=featured,
        new_arrival=new_arrival,
        best_seller=best_seller,
        search=search,
        limit=limit,
        skip=skip,
        summary=summary
    )
    return products

@app.get("/api/products/next-sku")
async def get_next_product_sku():
    next_sku = await crud.get_next_sku()
    return {"next_sku": next_sku}

@app.get("/api/products/slug/{slug}", response_model=Product)
async def get_product_by_slug(slug: str, response: Response):
    response.headers["Cache-Control"] = "public, max-age=30, stale-while-revalidate=300"
    product = await crud.get_product_by_slug(slug)
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product with slug '{slug}' not found"
        )
    return product
@app.get("/api/products/{product_id}", response_model=Product)
async def get_product(product_id: str, response: Response):
    response.headers["Cache-Control"] = "public, max-age=30, stale-while-revalidate=300"
    product = await crud.get_product_by_id(product_id)
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product with ID '{product_id}' not found"
        )
    return product

@app.get("/sitemap.xml", response_class=Response)
@app.get("/api/sitemap.xml", response_class=Response)
async def get_dynamic_sitemap():
    """Generates dynamic XML sitemap of all active products and core landing pages for Googlebot."""
    products = await crud.get_all_products_for_sitemap()
    today_str = datetime.utcnow().strftime("%Y-%m-%d")

    xml_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        '  <!-- Core Landing Pages -->',
        '  <url>',
        '    <loc>https://banaokuch3d.in/</loc>',
        f'    <lastmod>{today_str}</lastmod>',
        '    <changefreq>daily</changefreq>',
        '    <priority>1.0</priority>',
        '  </url>',
        '  <url>',
        '    <loc>https://banaokuch3d.in/?page=catalog</loc>',
        f'    <lastmod>{today_str}</lastmod>',
        '    <changefreq>daily</changefreq>',
        '    <priority>0.9</priority>',
        '  </url>',
        '  <url>',
        '    <loc>https://banaokuch3d.in/?page=about</loc>',
        '    <changefreq>monthly</changefreq>',
        '    <priority>0.5</priority>',
        '  </url>',
        '  <url>',
        '    <loc>https://banaokuch3d.in/?page=shipping</loc>',
        '    <changefreq>monthly</changefreq>',
        '    <priority>0.5</priority>',
        '  </url>',
        '  <url>',
        '    <loc>https://banaokuch3d.in/?page=terms</loc>',
        '    <changefreq>monthly</changefreq>',
        '    <priority>0.4</priority>',
        '  </url>',
        '  <url>',
        '    <loc>https://banaokuch3d.in/?page=refund</loc>',
        '    <changefreq>monthly</changefreq>',
        '    <priority>0.4</priority>',
        '  </url>',
        '  <url>',
        '    <loc>https://banaokuch3d.in/?page=privacy</loc>',
        '    <changefreq>monthly</changefreq>',
        '    <priority>0.4</priority>',
        '  </url>',
        '  <!-- Product Deep Links for Google Search Indexing -->',
    ]

    for p in products:
        slug = p["slug"]
        lastmod = p.get("lastmod") or today_str
        xml_lines.extend([
            '  <url>',
            f'    <loc>https://banaokuch3d.in/product/{slug}</loc>',
            f'    <lastmod>{lastmod}</lastmod>',
            '    <changefreq>weekly</changefreq>',
            '    <priority>0.8</priority>',
            '  </url>'
        ])

    xml_lines.append('</urlset>')
    xml_content = "\n".join(xml_lines)

    return Response(content=xml_content, media_type="application/xml")

@app.post("/api/products", response_model=Product, status_code=status.HTTP_201_CREATED)
async def upload_product(product: ProductCreate, current_admin: dict = Depends(get_current_admin_user)):
    # Check if product slug exists
    existing = await crud.get_product_by_slug(product.slug)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Product with slug '{product.slug}' already exists."
        )
    new_product = await crud.create_product(product)
    return new_product

@app.put("/api/products/{product_id}", response_model=Product)
async def update_product(product_id: str, product_update: ProductUpdate, current_admin: dict = Depends(get_current_admin_user)):
    if product_update.slug and product_update.slug.strip():
        db = crud.get_database()
        if crud.ObjectId.is_valid(product_id):
            existing = await db.products.find_one({"slug": product_update.slug.strip(), "_id": {"$ne": crud.ObjectId(product_id)}})
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Product slug '{product_update.slug}' is already used by another product."
                )
    product = await crud.update_product(product_id, product_update)
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product with ID '{product_id}' not found or invalid format"
        )
    return product

@app.delete("/api/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(product_id: str, current_admin: dict = Depends(get_current_admin_user)):
    success = await crud.delete_product(product_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product with ID '{product_id}' not found or invalid format"
        )
    return

# --- Customer Reviews Routes ---
@app.get("/api/reviews")
async def get_customer_reviews(response: Response):
    response.headers["Cache-Control"] = "public, max-age=60, stale-while-revalidate=300"
    return await crud.get_reviews()

@app.post("/api/reviews", status_code=status.HTTP_201_CREATED)
async def create_customer_review(review_data: ReviewCreate, current_admin: dict = Depends(get_current_admin_user)):
    if not review_data.name.strip() or not review_data.product.strip() or not review_data.short_review.strip() or not review_data.image.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Customer name, product name, short review, and DM screenshot/image are required"
        )
    created = await crud.create_review(review_data)
    if not created:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save review"
        )
    return created

@app.delete("/api/reviews/{review_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_customer_review(review_id: str, current_admin: dict = Depends(get_current_admin_user)):
    success = await crud.delete_review(review_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Review with ID '{review_id}' not found"
        )
    return

# --- Verified-Buyer Per-Product Reviews Routes ---
@app.get("/api/products/{product_id}/reviews")
async def get_product_reviews(product_id: str):
    return await crud.get_product_reviews_bundle(product_id)

@app.get("/api/products/{product_id}/review-eligibility")
async def get_product_review_eligibility(product_id: str, current_user: dict = Depends(get_current_user)):
    return await crud.get_user_review_eligibility(current_user["_id"], product_id)

@app.post("/api/products/{product_id}/reviews", status_code=status.HTTP_201_CREATED)
async def submit_verified_product_review(
    product_id: str,
    payload: ProductReviewCreate,
    current_user: dict = Depends(get_current_user)
):
    if not payload.comment or len(payload.comment.strip()) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter a review comment (at least 3 characters)."
        )
    try:
        return await crud.save_verified_product_review(current_user, product_id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))

# --- Auth Routes ---
@app.post("/api/auth/register")
async def register(user_data: UserRegister, request: Request):
    client_ip = get_client_ip(request)
    rate_limiter.check_rate_limit(
        identifier=f"user_register:{client_ip}",
        max_requests=5,
        window_seconds=120,
        custom_message="Too many registration attempts. Please wait 2 minutes (120 seconds)."
    )
    user = await crud.register_user(user_data)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )
    token = await crud.create_session(user["_id"])
    return {"token": token, "user": user}

@app.post("/api/auth/login")
async def login(credentials: UserLogin, request: Request):
    client_ip = get_client_ip(request)
    rate_limiter.check_rate_limit(
        identifier=f"user_login:{client_ip}",
        max_requests=5,
        window_seconds=120,
        custom_message="Too many login attempts. Please wait 2 minutes (120 seconds)."
    )
    user = await crud.authenticate_user(credentials.email, credentials.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password"
        )
    token = await crud.create_session(user["_id"])
    return {"token": token, "user": user}

@app.get("/api/auth/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    return current_user

@app.put("/api/auth/me")
async def update_me(payload: UserProfileUpdate, current_user: dict = Depends(get_current_user)):
    updated_user = await crud.update_user_profile(
        current_user["_id"],
        payload.name,
        payload.email,
        payload.saved_address
    )
    return updated_user

@app.post("/api/auth/dev-login")
async def dev_login(credentials: UserDevLogin):
    if is_prod:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Development login endpoint is strictly disabled in production."
        )
    user = await crud.dev_login_or_register(credentials.phone)
    token = await crud.create_session(user["_id"])
    return {"token": token, "user": user}

# --- OTP Verification Routers ---
import random
from datetime import datetime, timedelta

# In-memory OTP database mapping phone numbers to OTP verification records
otp_store = {}

@app.post("/api/auth/otp/send")
async def send_otp(payload: UserOTPSend, request: Request):
    if is_prod:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Legacy OTP endpoint is disabled in production."
        )
    client_ip = get_client_ip(request)
    rate_limiter.check_rate_limit(
        identifier=f"otp_send:{client_ip}:{payload.phone}",
        max_requests=3,
        window_seconds=120,
        custom_message="Too many OTP requests for this number. Please wait 2 minutes (120 seconds)."
    )

    otp = str(random.randint(100000, 999999))
    otp_store[payload.phone] = {
        "otp": otp,
        "name": payload.name,
        "expires_at": datetime.utcnow() + timedelta(minutes=2)
    }
    
    # Dev mode OTP console printout
    print(f"\n==================================================")
    print(f"[OTP DEV SERVICE] Mobile verification code for {payload.phone}:")
    print(f"CODE: {otp}")
    print(f"==================================================\n")
    
    return {"message": "OTP sent successfully", "phone": payload.phone, "otp": otp}

@app.post("/api/auth/otp/verify")
async def verify_otp(payload: UserOTPVerify, request: Request):
    if is_prod:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Legacy OTP endpoint is disabled in production."
        )
    client_ip = get_client_ip(request)
    rate_limiter.check_rate_limit(
        identifier=f"otp_verify:{client_ip}:{payload.phone}",
        max_requests=5,
        window_seconds=120,
        custom_message="Too many OTP verification attempts. Please wait 2 minutes (120 seconds)."
    )

    entry = otp_store.get(payload.phone)
    if not entry:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No OTP sent to this mobile number"
        )
    if entry["expires_at"] < datetime.utcnow():
        otp_store.pop(payload.phone, None)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP code has expired"
        )
    if entry["otp"] != payload.otp:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incorrect OTP code"
        )
    
    user = await crud.dev_login_or_register(payload.phone, entry["name"])
    token = await crud.create_session(user["_id"])
    
    # Clear OTP cache after validation
    otp_store.pop(payload.phone, None)
    
    return {"token": token, "user": user}

# --- Cart Routes ---
@app.get("/api/cart")
async def retrieve_cart(current_user: dict = Depends(get_current_user)):
    items = await crud.get_cart(current_user["_id"])
    return items

@app.post("/api/cart")
async def sync_cart(items: List[CartItemInput], current_user: dict = Depends(get_current_user)):
    items_dict = [crud.dump_model(item) for item in items]
    result = await crud.update_cart(current_user["_id"], items_dict)
    return result

@app.post("/api/cart/merge")
async def merge_guest_cart(payload: CartMergeInput, current_user: dict = Depends(get_current_user)):
    guest_items_dict = [crud.dump_model(item) for item in payload.items]
    result = await crud.merge_carts(current_user["_id"], guest_items_dict)
    return result

# --- Wishlist Routes ---
class WishlistAddInput(BaseModel):
    product_id: str

@app.get("/api/wishlist")
async def retrieve_wishlist(current_user: dict = Depends(get_current_user)):
    product_ids = await crud.get_wishlist(current_user["_id"])
    return product_ids

@app.post("/api/wishlist")
async def add_wishlist_item(payload: WishlistAddInput, current_user: dict = Depends(get_current_user)):
    result = await crud.add_to_wishlist(current_user["_id"], payload.product_id)
    return result

@app.delete("/api/wishlist/{product_id}")
async def delete_wishlist_item(product_id: str, current_user: dict = Depends(get_current_user)):
    result = await crud.remove_from_wishlist(current_user["_id"], product_id)
    return result

# --- Checkout Validation ---
@app.get("/api/checkout/validate")
async def validate_checkout(current_user: dict = Depends(get_current_user)):
    return {"authenticated": True, "user_id": current_user["_id"]}

# --- Razorpay Payment Routes ---
@app.get("/api/payment/config")
async def get_payment_config():
    return {
        "key_id": razorpay_service.key_id or "rzp_test_BK3D12345",
        "is_configured": razorpay_service.is_configured()
    }

@app.post("/api/payment/create-order")
async def create_razorpay_order(payload: PaymentOrderCreateInput, request: Request, current_user: Optional[dict] = Depends(get_optional_user)):
    client_ip = get_client_ip(request)
    rate_limiter.check_rate_limit(
        identifier=f"pay_order:{client_ip}",
        max_requests=10,
        window_seconds=60,
        custom_message="Too many checkout order attempts. Please wait 1 minute."
    )
    if payload.amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment amount must be greater than zero."
        )
    receipt_id = payload.receipt or f"rcpt_{int(datetime.utcnow().timestamp())}"
    res = await razorpay_service.create_razorpay_order(payload.amount, receipt_id)
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=res.get("error", "Failed to create Razorpay payment order")
        )
    return res

_whatsapp_dispatched = set()
_owner_whatsapp_dispatched = set()

async def send_owner_alert_once(order_id: str, payment_method: str, customer_phone: str):
    if not order_id:
        return
    clean_id = str(order_id).strip()
    if clean_id in _owner_whatsapp_dispatched:
        return
    should_send = await crud.mark_owner_whatsapp_sent(clean_id)
    if not should_send:
        return
    _owner_whatsapp_dispatched.add(clean_id)

    res = await whatsapp_service.send_owner_new_order_alert(
        order_id=clean_id,
        payment_method=payment_method,
        customer_phone=customer_phone,
    )
    if not res.get("sent"):
        _owner_whatsapp_dispatched.discard(clean_id)
        db = crud.get_database()
        if db is not None:
            await db.orders.update_one(
                {"$or": [{"order_id": clean_id}, {"receipt": clean_id}]},
                {"$unset": {"owner_whatsapp_sent": ""}}
            )
        logger.warning(f"[OWNER WA ALERT SKIPPED/FAILED] #{clean_id}: {res}")

async def send_whatsapp_once(order_id: str, phone: str, name: str, grand_total: float):
    if not order_id or not phone:
        logger.warning(f"[WHATSAPP SKIPPED] Missing order_id ({order_id}) or phone ({phone})")
        return
    
    clean_id = str(order_id).strip()
    
    # 1. In-memory deduplication (prevents concurrent microsecond background tasks)
    if clean_id in _whatsapp_dispatched:
        logger.info(f"[WHATSAPP DUP PREVENTED (MEMORY)] Confirmation already dispatched for order: {clean_id}")
        return

    # 2. Atomic MongoDB lock (only first caller successfully sets whatsapp_sent=True)
    should_send = await crud.mark_whatsapp_sent(clean_id)
    if not should_send:
        logger.info(f"[WHATSAPP DUP PREVENTED (DB)] Confirmation already sent for order: {clean_id}")
        return

    _whatsapp_dispatched.add(clean_id)

    logger.info(f"[WHATSAPP DISPATCH] Sending single order confirmation to {phone} for order #{clean_id}...")
    res = await whatsapp_service.send_order_confirmation_message(
        phone=phone,
        name=name,
        order_id=clean_id,
        grand_total=grand_total
    )
    if res.get("sent"):
        logger.info(f"[WHATSAPP SENT] Successfully delivered order confirmation for order #{clean_id}")
    else:
        # If delivery failed, clear lock so it can be retried
        _whatsapp_dispatched.discard(clean_id)
        db = crud.get_database()
        await db.orders.update_one(
            {"$or": [{"order_id": clean_id}, {"receipt": clean_id}]},
            {"$unset": {"whatsapp_sent": ""}}
        )
        logger.error(f"[WHATSAPP FAILED] Order confirmation could not be sent for #{clean_id}: {res}")

async def send_email_invoice_once(order: dict):
    if not order:
        return
    order_id = str(order.get("order_id") or order.get("_id") or "")
    if not order_id:
        return
    should_send = await crud.mark_email_sent(order_id)
    if should_send:
        sent = await asyncio.to_thread(email_service.send_order_invoice, order)
        if not sent:
            db = crud.get_database()
            if db is not None:
                await db.orders.update_one(
                    {"$or": [{"order_id": order_id}, {"receipt": order_id}]},
                    {"$unset": {"email_sent": ""}}
                )
    else:
        print(f"[EMAIL DUP PREVENTED] Invoice email already sent for order: {order_id}")

@app.post("/api/payment/verify")
async def verify_razorpay_payment(payload: PaymentVerifyInput, background_tasks: BackgroundTasks, current_user: Optional[dict] = Depends(get_optional_user)):
    valid = razorpay_service.verify_payment_signature(
        payload.razorpay_order_id,
        payload.razorpay_payment_id,
        payload.razorpay_signature
    )
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Razorpay payment signature verification failed"
        )

    existing_for_verify = await crud.get_order_by_identifier(payload.razorpay_order_id)
    if current_user and existing_for_verify and existing_for_verify.get("user_id") and existing_for_verify.get("user_id") != current_user["_id"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot verify payment for another user's order."
        )

    updated_order = await crud.update_order_payment_status(
        identifier=payload.razorpay_order_id,
        payment_status="paid",
        order_status="Processing",
        razorpay_payment_id=payload.razorpay_payment_id
    )
    if updated_order:
        order_id = updated_order.get("order_id", payload.razorpay_order_id)
        background_tasks.add_task(
            send_whatsapp_once,
            order_id=order_id,
            phone=updated_order.get("phone", ""),
            name=updated_order.get("name", "Customer"),
            grand_total=float(updated_order.get("grand_total", 0.0))
        )
        background_tasks.add_task(
            send_email_invoice_once,
            order=updated_order
        )
        background_tasks.add_task(
            send_owner_alert_once,
            order_id=order_id,
            payment_method=updated_order.get("payment_method", "Online"),
            customer_phone=updated_order.get("phone", "")
        )


    return {"success": True, "message": "Razorpay payment verified successfully", "order": updated_order}

@app.post("/api/payment/create-link")
async def create_payment_link_endpoint(payload: PaymentLinkCreateInput, request: Request, current_user: Optional[dict] = Depends(get_optional_user)):
    client_ip = get_client_ip(request)
    rate_limiter.check_rate_limit(
        identifier=f"pay_link:{client_ip}",
        max_requests=10,
        window_seconds=60,
        custom_message="Too many checkout link attempts. Please wait 1 minute."
    )
    if payload.amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment amount must be greater than zero."
        )
    checkout_user_id = await resolve_checkout_user_id(current_user, payload.phone)
    # Pre-create pending order in DB so webhook can find it instantly when payment completes
    existing_order = await crud.get_order_by_identifier(payload.receipt)
    if current_user and existing_order and existing_order.get("user_id") and existing_order.get("user_id") != checkout_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Order reference belongs to another account."
        )
    if not existing_order:
        try:
            pending_data = OrderCreateInput(
                order_id=payload.receipt,
                name=payload.name,
                email=payload.email,
                phone=payload.phone,
                address=payload.address or "Pending Delivery Address",
                payment_method="Razorpay Hosted Redirect",
                items=payload.items or [],
                grand_total=payload.amount,
                status="Pending Payment",
                payment_status="pending"
            )
            await crud.create_order(checkout_user_id, pending_data)
            print(f"[PAYMENT LINK] Pre-created pending order in DB: {payload.receipt}")
        except Exception as e:
            print(f"[PAYMENT LINK] Warning pre-creating order in DB: {e}")

    res = await razorpay_service.create_payment_link(
        payload.amount,
        payload.receipt,
        payload.name,
        payload.email,
        payload.phone,
        payload.callback_url
    )
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=res.get("error", "Failed to create Razorpay hosted payment link")
        )

    # Save payment short_url on order document so user can resume payment anytime from Order History
    try:
        await crud.update_order_payment_link_info(
            order_id=payload.receipt,
            short_url=res.get("short_url"),
            razorpay_order_id=res.get("plink_id")
        )
    except Exception as e:
        print(f"[PAYMENT LINK] Warning saving short_url on order: {e}")

    return res

@app.post("/api/payment/verify-link")
async def verify_payment_link_endpoint(payload: PaymentLinkVerifyInput, background_tasks: BackgroundTasks, current_user: Optional[dict] = Depends(get_optional_user)):
    valid = razorpay_service.verify_payment_link_signature(
        payload.razorpay_payment_link_id,
        payload.razorpay_payment_link_reference_id,
        payload.razorpay_payment_link_status,
        payload.razorpay_payment_id,
        payload.razorpay_signature
    )
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Razorpay payment link signature verification failed"
        )

    if payload.razorpay_payment_link_status == "paid":
        existing_link_order = await crud.get_order_by_identifier(payload.razorpay_payment_link_reference_id)
        if current_user and existing_link_order and existing_link_order.get("user_id") and existing_link_order.get("user_id") != current_user["_id"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot verify payment link for another user's order."
            )
        updated_order = await crud.update_order_payment_status(
            identifier=payload.razorpay_payment_link_reference_id,
            payment_status="paid",
            order_status="Processing",
            razorpay_payment_id=payload.razorpay_payment_id
        )
        if updated_order:
            order_id = updated_order.get("order_id", payload.razorpay_payment_link_reference_id)
            background_tasks.add_task(
                send_whatsapp_once,
                order_id=order_id,
                phone=updated_order.get("phone", ""),
                name=updated_order.get("name", "Customer"),
                grand_total=float(updated_order.get("grand_total", 0.0))
            )
            background_tasks.add_task(
                send_email_invoice_once,
                order=updated_order
            )
            background_tasks.add_task(
                send_owner_alert_once,
                order_id=order_id,
                payment_method=updated_order.get("payment_method", "Razorpay UPI"),
                customer_phone=updated_order.get("phone", "")
            )



    return {"success": True, "message": "Razorpay payment link signature verified successfully"}

@app.post("/api/payment/webhook")
async def razorpay_webhook(request: Request, background_tasks: BackgroundTasks):
    raw_body = await request.body()
    signature = request.headers.get("X-Razorpay-Signature", "")

    is_valid = razorpay_service.verify_webhook_signature(raw_body, signature)
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Razorpay webhook signature"
        )

    try:
        event_data = await request.json()
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON payload in webhook request"
        )

    event_type = event_data.get("event")
    payload = event_data.get("payload", {})

    print(f"\n==================================================")
    print(f"[RAZORPAY WEBHOOK] Received event: {event_type}")
    print(f"==================================================\n")

    if event_type in ("payment.captured", "order.paid"):
        payment_entity = payload.get("payment", {}).get("entity", {})
        order_entity = payload.get("order", {}).get("entity", {})

        razorpay_payment_id = payment_entity.get("id")
        razorpay_order_id = payment_entity.get("order_id") or order_entity.get("id")
        notes = payment_entity.get("notes", {}) or order_entity.get("notes", {})
        order_id_note = notes.get("order_id") or notes.get("receipt")
        receipt = payment_entity.get("receipt") or order_entity.get("receipt")

        candidates = [c for c in [order_id_note, receipt, razorpay_order_id] if c]

        updated_order = None
        for candidate in candidates:
            updated_order = await crud.update_order_payment_status(
                identifier=candidate,
                payment_status="paid",
                order_status="Processing",
                razorpay_payment_id=razorpay_payment_id,
                razorpay_order_id=razorpay_order_id
            )
            if updated_order:
                print(f"[RAZORPAY WEBHOOK] Order successfully marked as PAID for identifier: {candidate}")
                order_id = updated_order.get("order_id", candidate)
                background_tasks.add_task(
                    send_whatsapp_once,
                    order_id=order_id,
                    phone=updated_order.get("phone", ""),
                    name=updated_order.get("name", "Customer"),
                    grand_total=float(updated_order.get("grand_total", 0.0))
                )
                background_tasks.add_task(
                    send_email_invoice_once,
                    order=updated_order
                )
                background_tasks.add_task(
                    send_owner_alert_once,
                    order_id=order_id,
                    payment_method=updated_order.get("payment_method", "Online"),
                    customer_phone=updated_order.get("phone", "")
                )
                break


        if not updated_order:
            print(f"[RAZORPAY WEBHOOK] Warning: Order not found for identifiers: {candidates}")

    elif event_type == "payment.failed":
        payment_entity = payload.get("payment", {}).get("entity", {})
        razorpay_payment_id = payment_entity.get("id")
        razorpay_order_id = payment_entity.get("order_id")
        error_description = payment_entity.get("error_description", "Payment transaction failed")
        error_reason = payment_entity.get("error_reason") or payment_entity.get("error_code")
        notes = payment_entity.get("notes", {})
        order_id_note = notes.get("order_id") or notes.get("receipt")
        receipt = payment_entity.get("receipt")

        candidates = [c for c in [order_id_note, receipt, razorpay_order_id] if c]

        updated_order = None
        for candidate in candidates:
            updated_order = await crud.update_order_payment_status(
                identifier=candidate,
                payment_status="failed",
                order_status="Payment Failed",
                razorpay_payment_id=razorpay_payment_id,
                razorpay_order_id=razorpay_order_id,
                failure_reason=f"{error_description} ({error_reason})" if error_reason else error_description
            )
            if updated_order:
                print(f"[RAZORPAY WEBHOOK] Order marked as FAILED for identifier: {candidate}")
                break

        if not updated_order:
            print(f"[RAZORPAY WEBHOOK] Warning: Order not found for identifiers: {candidates}")

    elif event_type == "payment_link.paid":
        link_entity = payload.get("payment_link", {}).get("entity", {})
        payment_entity = payload.get("payment", {}).get("entity", {})
        reference_id = link_entity.get("reference_id")
        razorpay_payment_id = payment_entity.get("id") or link_entity.get("payment_id")

        if reference_id:
            updated_order = await crud.update_order_payment_status(
                identifier=reference_id,
                payment_status="paid",
                order_status="Processing",
                razorpay_payment_id=razorpay_payment_id
            )
            if updated_order:
                print(f"[RAZORPAY WEBHOOK] Payment Link Order marked as PAID for ref: {reference_id}")
                order_id = updated_order.get("order_id", reference_id)
                background_tasks.add_task(
                    send_whatsapp_once,
                    order_id=order_id,
                    phone=updated_order.get("phone", ""),
                    name=updated_order.get("name", "Customer"),
                    grand_total=float(updated_order.get("grand_total", 0.0))
                )
                background_tasks.add_task(
                    send_email_invoice_once,
                    order=updated_order
                )
                background_tasks.add_task(
                    send_owner_alert_once,
                    order_id=order_id,
                    payment_method=updated_order.get("payment_method", "Razorpay UPI"),
                    customer_phone=updated_order.get("phone", "")
                )

    elif event_type in ("payment_link.cancelled", "payment_link.expired"):
        link_entity = payload.get("payment_link", {}).get("entity", {})
        reference_id = link_entity.get("reference_id")
        if reference_id:
            await crud.update_order_payment_status(
                identifier=reference_id,
                payment_status="failed",
                order_status="Payment Cancelled",
                failure_reason=f"Payment link {event_type.split('.')[1]}"
            )

    return {"status": "ok", "event": event_type}

@app.post("/api/orders")
async def create_new_order(payload: OrderCreateInput, background_tasks: BackgroundTasks, request: Request, current_user: Optional[dict] = Depends(get_optional_user)):
    client_ip = get_client_ip(request)
    rate_limiter.check_rate_limit(
        identifier=f"create_order:{client_ip}",
        max_requests=15,
        window_seconds=60,
        custom_message="Too many orders placed in a short window. Please wait 1 minute."
    )
    checkout_user_id = await resolve_checkout_user_id(current_user, payload.phone)
    try:
        order = await crud.create_order(checkout_user_id, payload)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if order:
        is_cod = payload.payment_method.lower() in ("cod", "cash on delivery", "cash_on_delivery")
        is_paid = (order.get("payment_status") or "").lower() == "paid"

        if is_cod or is_paid:
            background_tasks.add_task(
                send_whatsapp_once,
                order_id=payload.order_id,
                phone=payload.phone,
                name=payload.name,
                grand_total=payload.grand_total
            )
            background_tasks.add_task(
                send_email_invoice_once,
                order=order
            )
            background_tasks.add_task(
                send_owner_alert_once,
                order_id=payload.order_id,
                payment_method=payload.payment_method,
                customer_phone=payload.phone
            )
    return order




@app.get("/api/orders")
async def get_my_orders(current_user: dict = Depends(get_current_user)):
    orders = await crud.get_user_orders(current_user["_id"])
    return orders

# --- Admin Authentication Routes ---
@app.api_route("/api/admin/login", methods=["POST", "OPTIONS"])
async def admin_login_endpoint(request: Request, payload: Optional[AdminLoginInput] = None):
    if request.method == "OPTIONS":
        return Response(status_code=200)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing admin login credentials."
        )
    client_ip = get_client_ip(request)
    rate_limiter.check_rate_limit(
        identifier=f"admin_login:{client_ip}",
        max_requests=10,
        window_seconds=60,
        custom_message="Too many admin login attempts. Please wait 1 minute."
    )
    user = await crud.authenticate_admin_user(payload.login_id, payload.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin credentials or unauthorized account."
        )
    token = await crud.create_session(user["_id"])
    return {
        "success": True,
        "token": token,
        "user": {
            "id": user["_id"],
            "name": user.get("name", "Admin"),
            "email": user.get("email"),
            "role": user.get("role", "admin")
        }
    }

@app.get("/api/admin/me")
async def get_admin_me(current_admin: dict = Depends(get_current_admin_user)):
    return {
        "authenticated": True,
        "admin": {
            "id": current_admin.get("_id"),
            "name": current_admin.get("name", "Admin"),
            "email": current_admin.get("email"),
            "role": current_admin.get("role", "admin")
        }
    }

@app.get("/api/admin/orders")
async def get_admin_orders(current_admin: dict = Depends(get_current_admin_user)):
    orders = await crud.get_all_orders()
    return orders

@app.get("/api/admin/users")
async def get_admin_users(current_admin: dict = Depends(get_current_admin_user)):
    users = await crud.get_admin_users_list()
    return users

# --- Real-Time Live Visitor Tracking ---
class VisitorHeartbeatInput(BaseModel):
    visitor_id: str
    page: Optional[str] = "/"
    title: Optional[str] = "Banaokuch3D"

class VisitorLeaveInput(BaseModel):
    visitor_id: str

_active_visitors: Dict[str, Dict[str, Any]] = {}
VISITOR_TTL_SECONDS = 45

def get_live_visitors_data() -> Dict[str, Any]:
    now = time.time()
    # Prune expired visitors (> 45s without heartbeat)
    expired_ids = [vid for vid, data in _active_visitors.items() if now - data.get("last_seen", 0) > VISITOR_TTL_SECONDS]
    for vid in expired_ids:
        del _active_visitors[vid]

    page_counts: Dict[str, int] = defaultdict(int)
    for data in _active_visitors.values():
        p = data.get("page", "/")
        page_counts[p] += 1

    return {
        "live_count": len(_active_visitors),
        "page_breakdown": [{"page": p, "count": c} for p, c in sorted(page_counts.items(), key=lambda x: x[1], reverse=True)]
    }

@app.post("/api/analytics/heartbeat")
async def visitor_heartbeat(payload: VisitorHeartbeatInput):
    vid = (payload.visitor_id or "").strip()[:128]
    if not vid:
        return {"status": "ignored"}
    now = time.time()
    # Prune stale visitors and bound in-memory dict size
    expired_ids = [k for k, v in _active_visitors.items() if now - v.get("last_seen", 0) > VISITOR_TTL_SECONDS]
    for k in expired_ids:
        del _active_visitors[k]
    if len(_active_visitors) >= 5000 and vid not in _active_visitors:
        return {"status": "ok", "live_count": len(_active_visitors)}
    _active_visitors[vid] = {
        "last_seen": now,
        "page": (payload.page or "/")[:256],
        "title": (payload.title or "Banaokuch3D")[:256]
    }
    return {"status": "ok", "live_count": len(_active_visitors)}

@app.post("/api/analytics/leave")
async def visitor_leave(payload: VisitorLeaveInput):
    if payload.visitor_id in _active_visitors:
        del _active_visitors[payload.visitor_id]
    return {"status": "ok"}

@app.get("/api/admin/live-visitors")
async def get_admin_live_visitors(current_admin: dict = Depends(get_current_admin_user)):
    return get_live_visitors_data()

@app.get("/api/admin/analytics")
async def get_admin_analytics_endpoint(current_admin: dict = Depends(get_current_admin_user)):
    analytics = await crud.get_admin_analytics()
    live_data = get_live_visitors_data()
    analytics["live_visitors"] = live_data["live_count"]
    analytics["live_page_breakdown"] = live_data["page_breakdown"]
    return analytics

@app.put("/api/admin/orders/{order_id}/status")
async def update_admin_order_status(order_id: str, payload: OrderStatusUpdateInput, current_admin: dict = Depends(get_current_admin_user)):
    updated = await crud.update_order_status_by_admin(
        order_id=order_id,
        new_status=payload.status,
        tracking_id=payload.tracking_id,
        courier_name=payload.courier_name,
        notify_whatsapp=payload.notify_whatsapp,
        is_prepared=payload.is_prepared
    )
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order with ID '{order_id}' not found"
        )

    if payload.notify_whatsapp and updated.get("phone"):
        tr_id = payload.tracking_id or updated.get("tracking_id") or "N/A"
        cour = payload.courier_name or updated.get("courier_name") or "Standard Courier"
        try:
            await whatsapp_service.send_tracking_message(
                phone=updated["phone"],
                order_id=order_id,
                tracking_id=tr_id,
                courier_name=cour
            )
            print(f"[WHATSAPP SENT] Sent tracking ID '{tr_id}' for order #{order_id} to {updated['phone']}")
        except Exception as e:
            print(f"[WHATSAPP ERROR] Failed to send tracking message: {e}")

    return {"success": True, "order": updated}


@app.put("/api/admin/orders/{order_id}/toggle-prepared")
async def toggle_admin_order_prepared(order_id: str, request: Request, current_admin: dict = Depends(get_current_admin_user)):
    try:
        body = await request.json()
    except Exception:
        body = {}
    is_prepared = bool(body.get("is_prepared", True))
    updated = await crud.set_order_prepared_status(order_id, is_prepared)
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order with ID '{order_id}' not found"
        )
    return {"success": True, "order": updated}


@app.post("/api/admin/orders/{order_id}/resend-confirmation")
async def resend_order_confirmation(order_id: str, current_admin: dict = Depends(get_current_admin_user)):
    order = await crud.get_order_by_identifier(order_id)
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order with ID '{order_id}' not found"
        )
    
    phone = order.get("phone", "")
    name = order.get("name", "Customer")
    grand_total = float(order.get("grand_total", 0.0))
    email = order.get("email", "")

    whatsapp_res = None
    if phone:
        whatsapp_res = await whatsapp_service.send_order_confirmation_message(
            phone=phone,
            name=name,
            order_id=order_id,
            grand_total=grand_total
        )
        
    email_sent = False
    if email:
        email_sent = await asyncio.to_thread(email_service.send_order_invoice, order)

    return {"success": True, "whatsapp_res": whatsapp_res, "email_sent": email_sent}


@app.post("/api/admin/orders/{order_id}/notify-owner")
async def notify_owner_new_order_admin(order_id: str, current_admin: dict = Depends(get_current_admin_user)):
    order = await crud.get_order_by_identifier(order_id)
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order with ID '{order_id}' not found"
        )
    res = await whatsapp_service.send_owner_new_order_alert(
        order_id=order.get("order_id") or order_id,
        payment_method=order.get("payment_method", "COD"),
        customer_phone=order.get("phone", "")
    )
    if not res.get("sent"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=res.get("reason") or res.get("error") or "Failed to send owner WhatsApp alert"
        )
    return {"success": True, "message": f"New order WhatsApp alert sent to {res.get('to')}", "whatsapp_res": res}


@app.post("/api/admin/orders/{order_id}/send-invoice")
async def send_order_invoice_admin(order_id: str, current_admin: dict = Depends(get_current_admin_user)):
    order = await crud.get_order_by_identifier(order_id)
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order with ID '{order_id}' not found"
        )
    email = order.get("email", "")
    if not email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Order does not contain a customer email address"
        )
    sent, detail_msg = await asyncio.to_thread(email_service.send_order_invoice_with_details, order)
    if not sent:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=detail_msg or "Failed to dispatch invoice email."
        )
    return {"success": True, "message": f"Order confirmation & invoice email sent to {email}"}


@app.get("/api/settings")
async def get_settings(response: Response):
    response.headers["Cache-Control"] = "public, max-age=60, stale-while-revalidate=300"
    settings = await crud.get_store_settings()
    return settings


@app.put("/api/settings")
async def update_settings(settings_data: StoreSettings, current_admin: dict = Depends(get_current_admin_user)):
    settings = await crud.update_store_settings(settings_data)
    return settings


