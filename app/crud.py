import re
import secrets
from bson import ObjectId
from datetime import datetime
from typing import List, Optional, Dict, Any
from app.models import ProductCreate, ProductUpdate, StoreSettings, ReviewCreate, ProductReviewCreate
from app.database import get_database

def dump_model(model_obj, **kwargs):
    if hasattr(model_obj, "model_dump"):
        return model_obj.model_dump(**kwargs)
    elif hasattr(model_obj, "dict"):
        return model_obj.dict(**kwargs)
    return dict(model_obj)

def sanitize_user(user: Optional[dict]) -> Optional[dict]:
    if not user:
        return None
    user["_id"] = str(user["_id"])
    user.pop("password", None)
    return user

def helper_product(product) -> dict:
    if not product:
        return {}
    product["_id"] = str(product["_id"])
    sku_val = (product.get("SKU") or product.get("sku") or "").strip()
    product["SKU"] = sku_val
    product["sku"] = sku_val
    # Inject defaults for boolean toggle fields that may be missing from older DB documents
    if "enable_a5" not in product or product["enable_a5"] is None:
        product["enable_a5"] = True
    if "enable_a4" not in product or product["enable_a4"] is None:
        product["enable_a4"] = True
    if "enable_a3" not in product or product["enable_a3"] is None:
        product["enable_a3"] = True
    return product

async def get_products(
    category: Optional[str] = None,
    tag: Optional[str] = None,
    featured: Optional[bool] = None,
    new_arrival: Optional[bool] = None,
    best_seller: Optional[bool] = None,
    published_only: bool = True,
    search: Optional[str] = None,
    limit: int = 50,
    skip: int = 0,
    summary: bool = False
) -> List[dict]:
    db = get_database()
    query: Dict[str, Any] = {}

    if published_only:
        query["published"] = True
    
    if category:
        clean_cat = category.strip()
        clean_lower = clean_cat.lower()
        if clean_lower in ["collage/block kits", "all collage kits", "all collage", "collage kits", "collage / block kits", "collage / block kit"]:
            query["category"] = {"$regex": "collage|colage|wall", "$options": "i"}
        elif "meme" in clean_lower or "funny" in clean_lower or "humor" in clean_lower:
            query["category"] = {"$regex": "meme|funny|humor", "$options": "i"}
        elif clean_lower in ["custom 3d prints", "custom 3d print", "custom 3d logo upload"]:
            query["$or"] = [
                {"category": {"$regex": r"custom[\s_-]*3d", "$options": "i"}},
                {"allow_photo_upload": True}
            ]
        elif clean_lower in ["logo signs", "logo sign"]:
            query["$or"] = [
                {"category": {"$regex": r"^(logo\s*signs?|special\s*edition|.*logo.*|desk\s*stand.*)$", "$options": "i"}},
                {"title": {"$regex": r"(logo|sign|desk|collectible|medallion)", "$options": "i"}}
            ]
        elif clean_lower in ["anime figures", "anime figure"]:
            query["$or"] = [
                {"category": {"$regex": r"(anime|figure)", "$options": "i"}},
                {"title": {"$regex": r"(anime|figure)", "$options": "i"}}
            ]
        elif clean_lower in ["props", "prop"]:
            query["$or"] = [
                {"category": {"$regex": r"(prop|cosplay|mask|helmet|replica)", "$options": "i"}},
                {"title": {"$regex": r"(prop|cosplay|mask|helmet|replica)", "$options": "i"}}
            ]
        elif clean_lower in ["lamp / light box", "lamp/light box", "lamp / ligh box"]:
            query["$or"] = [
                {"category": {"$regex": r"(lamp|light\s*box|lightbox|backlit)", "$options": "i"}},
                {"title": {"$regex": r"(lamp|light\s*box|lightbox)", "$options": "i"}}
            ]
        elif clean_lower in ["custom name / signs / logo", "custom name/signs/logo"]:
            query["$or"] = [
                {"category": {"$regex": r"(custom\s*name|nameplate|signage|customization)", "$options": "i"}},
                {"title": {"$regex": r"(custom\s*name|nameplate|signage)", "$options": "i"}}
            ]
        else:
            pattern = re.escape(clean_cat).replace(r"\/", "[/ ]*").replace(r"\ ", r"[\s_-]*")
            pattern = re.sub(r'posters?', 'posters?', pattern, flags=re.IGNORECASE)
            pattern = re.sub(r'supercars?', 'supercars?', pattern, flags=re.IGNORECASE)
            pattern = re.sub(r'superbikes?', 'superbikes?', pattern, flags=re.IGNORECASE)
            pattern = pattern.replace("Colage", "Colla?ge").replace("colage", "colla?ge")
            query["category"] = {"$regex": f"^{pattern}$", "$options": "i"}
        
    if tag:
        query["tags"] = tag

    if featured is not None:
        query["featured"] = featured

    if new_arrival is not None:
        query["new_arrival"] = new_arrival

    if best_seller is not None:
        query["best_seller"] = best_seller

    if search:
        # Case-insensitive search on SKU, title, short_description, description, category, and tags
        query["$or"] = [
            {"SKU": {"$regex": search, "$options": "i"}},
            {"sku": {"$regex": search, "$options": "i"}},
            {"title": {"$regex": search, "$options": "i"}},
            {"short_description": {"$regex": search, "$options": "i"}},
            {"description": {"$regex": search, "$options": "i"}},
            {"category": {"$regex": search, "$options": "i"}},
            {"tags": {"$regex": search, "$options": "i"}}
        ]

    projection = {"description": 0, "specifications": 0, "gallery": 0} if summary else None
    cursor = db.products.find(query, projection).sort([("pinned_to_top", -1), ("created_at", -1)]).skip(skip).limit(limit)
    products = []
    async for product in cursor:
        products.append(helper_product(product))
    return products

async def get_product_by_id(product_id: str) -> Optional[dict]:
    db = get_database()
    if not ObjectId.is_valid(product_id):
        return None
    product = await db.products.find_one({"_id": ObjectId(product_id)})
    return helper_product(product) if product else None

async def get_product_by_slug(slug: str) -> Optional[dict]:
    db = get_database()
    product = await db.products.find_one({"slug": slug})
    if not product and ObjectId.is_valid(slug):
        product = await db.products.find_one({"_id": ObjectId(slug)})
    return helper_product(product) if product else None

async def get_next_sku(db=None) -> str:
    if db is None:
        db = get_database()
    cursor = db.products.find({}, {"SKU": 1, "sku": 1})
    max_num = 0
    async for doc in cursor:
        val = (doc.get("SKU") or doc.get("sku") or "").strip()
        m = re.match(r"^(?:BK3D|MWM)-0*(\d+)$", val, re.IGNORECASE)
        if m:
            num = int(m.group(1))
            if num < 1000:
                if num > max_num:
                    max_num = num
            elif max_num >= 999 and num > max_num:
                max_num = num
    next_num = max_num + 1
    return f"BK3D-{next_num:03d}"

async def create_product(product_data: ProductCreate) -> dict:
    db = get_database()
    product_dict = dump_model(product_data)
    product_dict["created_at"] = datetime.utcnow()
    product_dict["updated_at"] = datetime.utcnow()
    
    # Guarantee SKU is populated and auto-incremented sequentially
    sku_val = (product_dict.get("SKU") or product_dict.get("sku") or "").strip()
    if not sku_val:
        sku_val = await get_next_sku(db)
    product_dict["SKU"] = sku_val
    product_dict["sku"] = sku_val
    
    # Ensure slug uniqueness when duplicating or adding products with matching titles
    base_slug = (product_dict.get("slug") or "product").strip()
    candidate_slug = base_slug
    suffix_num = 2
    while await db.products.find_one({"slug": candidate_slug}):
        candidate_slug = f"{base_slug}-{sku_val.lower()}" if suffix_num == 2 else f"{base_slug}-{sku_val.lower()}-{suffix_num}"
        suffix_num += 1
    product_dict["slug"] = candidate_slug
        
    result = await db.products.insert_one(product_dict)
    new_product = await db.products.find_one({"_id": result.inserted_id})
    return helper_product(new_product)

async def update_product(product_id: str, product_data: ProductUpdate) -> Optional[dict]:
    db = get_database()
    if not ObjectId.is_valid(product_id):
        return None
        
    update_dict = {k: v for k, v in dump_model(product_data, exclude_unset=True).items()}

    if not update_dict:
        return await get_product_by_id(product_id)
        
    update_dict["updated_at"] = datetime.utcnow()
    if "SKU" in update_dict or "sku" in update_dict:
        sku_val = (update_dict.get("SKU") or update_dict.get("sku") or "").strip()
        if sku_val:
            update_dict["SKU"] = sku_val
            update_dict["sku"] = sku_val
    
    await db.products.update_one(
        {"_id": ObjectId(product_id)},
        {"$set": update_dict}
    )
    return await get_product_by_id(product_id)

async def delete_product(product_id: str) -> bool:
    db = get_database()
    if not ObjectId.is_valid(product_id):
        return False
    result = await db.products.delete_one({"_id": ObjectId(product_id)})
    return result.deleted_count > 0

import os
import uuid
import bcrypt
import logging
from app.models import UserRegister

logger = logging.getLogger("banaokuch3d.crud")

def hash_password(password: str) -> str:
    """Hashes a plaintext password using bcrypt."""
    if not password:
        return ""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")

def verify_password(plain_password: str, hashed_or_plain: str) -> bool:
    """Verifies a password with bcrypt, falling back to plaintext for legacy migration."""
    if not plain_password or not hashed_or_plain:
        return False
    if hashed_or_plain.startswith(("$2a$", "$2b$", "$2y$")):
        try:
            return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_or_plain.encode("utf-8"))
        except Exception:
            return False
    return plain_password == hashed_or_plain

async def get_user_by_email(email: str) -> Optional[dict]:
    db = get_database()
    clean_email = email.strip().lower()
    user = await db.users.find_one({
        "$or": [
            {"email": clean_email},
            {"email": {"$regex": f"^{re.escape(clean_email)}$", "$options": "i"}}
        ]
    })
    if user:
        return sanitize_user(user)
    return None

async def get_user_by_phone(phone: str) -> Optional[dict]:
    db = get_database()
    user = await db.users.find_one({"phone": phone})
    if user:
        return sanitize_user(user)
    return None

async def dev_login_or_register(phone: str, name: Optional[str] = None) -> dict:
    db = get_database()
    user = await get_user_by_phone(phone)
    if not user:
        user_dict = {
            "phone": phone,
            "created_at": datetime.utcnow()
        }
        if name:
            user_dict["name"] = name
        result = await db.users.insert_one(user_dict)
        user = await db.users.find_one({"_id": result.inserted_id})
        return sanitize_user(user)
    elif name and not user.get("name"):
        await db.users.update_one({"_id": ObjectId(user["_id"])}, {"$set": {"name": name}})
        user["name"] = name
    return sanitize_user(user)

async def update_user_profile(
    user_id: str,
    name: Optional[str] = None,
    email: Optional[str] = None,
    saved_address: Optional[Any] = None
) -> Optional[dict]:
    db = get_database()
    if not ObjectId.is_valid(user_id):
        return None
    
    update_data: Dict[str, Any] = {}
    if name is not None:
        update_data["name"] = name
    if email is not None:
        update_data["email"] = email
    if saved_address is not None:
        update_data["saved_address"] = dump_model(saved_address) if not isinstance(saved_address, dict) else saved_address

    if update_data:
        update_data["updated_at"] = datetime.utcnow()
        await db.users.update_one(
            {"_id": ObjectId(user_id)},
            {"$set": update_data}
        )

    user = await db.users.find_one({"_id": ObjectId(user_id)})
    return sanitize_user(user)

async def register_user(user_data: UserRegister) -> Optional[dict]:
    db = get_database()
    clean_email = user_data.email.strip().lower()
    existing = await get_user_by_email(clean_email)
    if existing:
        return None
    user_dict = dump_model(user_data)
    user_dict["email"] = clean_email
    user_dict["role"] = "customer"
    user_dict["password"] = hash_password(user_data.password)
    user_dict["created_at"] = datetime.utcnow()
    result = await db.users.insert_one(user_dict)
    new_user = await db.users.find_one({"_id": result.inserted_id})
    return sanitize_user(new_user)

async def seed_initial_admin_user():
    """Ensure at least one admin user exists in MongoDB database without resetting passwords."""
    db = get_database()
    admin_email = os.getenv("ADMIN_EMAIL", "admin@banaokuch3d.com").strip().lower()
    admin_phone = os.getenv("ADMIN_PHONE", "9999999999").strip()
    admin_name = os.getenv("ADMIN_NAME", "Banaokuch3D Admin").strip()
    admin_password = os.getenv("ADMIN_PASSWORD", "AdminPassword123!")

    existing_admin = await db.users.find_one({
        "$or": [
            {"email": admin_email},
            {"email": {"$regex": f"^{re.escape(admin_email)}$", "$options": "i"}},
            {"phone": admin_phone}
        ],
        "role": "admin"
    })

    if not existing_admin:
        hashed_pw = hash_password(admin_password)
        admin_doc = {
            "email": admin_email,
            "phone": admin_phone,
            "name": admin_name,
            "password": hashed_pw,
            "role": "admin",
            "created_at": datetime.utcnow()
        }
        await db.users.insert_one(admin_doc)
        logger.info(f"[DATABASE SEED] Initial admin created: {admin_email}")
    else:
        # If admin exists but password is still legacy plaintext, automatically upgrade to bcrypt
        stored_pw = existing_admin.get("password", "")
        if stored_pw and not stored_pw.startswith(("$2a$", "$2b$", "$2y$")):
            new_hash = hash_password(stored_pw)
            await db.users.update_one({"_id": existing_admin["_id"]}, {"$set": {"password": new_hash}})
            logger.info(f"[DATABASE SEED] Upgraded admin password to bcrypt hash for {admin_email}")

async def authenticate_admin_user(login_id: str, password: str) -> Optional[dict]:
    """Authenticates admin user by email or phone and password using bcrypt."""
    db = get_database()
    clean_id = login_id.strip()
    user = await db.users.find_one({
        "$or": [
            {"email": {"$regex": f"^{re.escape(clean_id)}$", "$options": "i"}},
            {"phone": clean_id}
        ],
        "role": "admin"
    })
    if user:
        stored_pw = user.get("password", "")
        if verify_password(password, stored_pw):
            if not stored_pw.startswith(("$2a$", "$2b$", "$2y$")):
                new_hash = hash_password(password)
                await db.users.update_one({"_id": user["_id"]}, {"$set": {"password": new_hash}})
            user["_id"] = str(user["_id"])
            return user
    return None

async def authenticate_user(email: str, password: str) -> Optional[dict]:
    """Authenticates regular user by email and password using bcrypt."""
    db = get_database()
    clean_email = email.strip()
    user = await db.users.find_one({
        "email": {"$regex": f"^{re.escape(clean_email)}$", "$options": "i"}
    })
    if user:
        stored_pw = user.get("password", "")
        if verify_password(password, stored_pw):
            if not stored_pw.startswith(("$2a$", "$2b$", "$2y$")):
                new_hash = hash_password(password)
                await db.users.update_one({"_id": user["_id"]}, {"$set": {"password": new_hash}})
            return sanitize_user(user)
    return None

async def create_session(user_id: str) -> str:
    db = get_database()
    token = secrets.token_urlsafe(32)
    session_doc = {
        "token": token,
        "user_id": user_id,
        "created_at": datetime.utcnow()
    }
    await db.sessions.insert_one(session_doc)
    return token

async def get_user_by_session(token: str) -> Optional[dict]:
    db = get_database()
    session = await db.sessions.find_one({"token": token})
    if not session:
        return None
    user = await db.users.find_one({"_id": ObjectId(session["user_id"])})
    return sanitize_user(user)

async def get_cart(user_id: str) -> List[dict]:
    db = get_database()
    cart_doc = await db.carts.find_one({"user_id": user_id})
    if not cart_doc:
        return []
    return cart_doc.get("items", [])

async def update_cart(user_id: str, items: List[dict]) -> List[dict]:
    db = get_database()
    # Clean items to ensure they contain product_id and quantity
    cleaned_items = []
    for item in items:
        cleaned_items.append({
            "product_id": str(item["product_id"]),
            "quantity": int(item["quantity"])
        })
    await db.carts.update_one(
        {"user_id": user_id},
        {"$set": {"items": cleaned_items, "updated_at": datetime.utcnow()}},
        upsert=True
    )
    return cleaned_items

async def merge_carts(user_id: str, guest_items: List[dict]) -> List[dict]:
    db = get_database()
    current_items = await get_cart(user_id)
    
    # Merge logic
    merged = {item["product_id"]: item["quantity"] for item in current_items}
    for g_item in guest_items:
        g_pid = str(g_item["product_id"])
        g_qty = int(g_item["quantity"])
        if g_pid in merged:
            merged[g_pid] += g_qty # Combine quantities
        else:
            merged[g_pid] = g_qty
            
    items_list = [{"product_id": pid, "quantity": qty} for pid, qty in merged.items()]
    return await update_cart(user_id, items_list)

async def get_wishlist(user_id: str) -> List[str]:
    db = get_database()
    wl_doc = await db.wishlists.find_one({"user_id": user_id})
    if not wl_doc:
        return []
    return wl_doc.get("product_ids", [])

async def add_to_wishlist(user_id: str, product_id: str) -> List[str]:
    db = get_database()
    await db.wishlists.update_one(
        {"user_id": user_id},
        {"$addToSet": {"product_ids": product_id}, "$set": {"updated_at": datetime.utcnow()}},
        upsert=True
    )
    return await get_wishlist(user_id)

async def remove_from_wishlist(user_id: str, product_id: str) -> List[str]:
    db = get_database()
    await db.wishlists.update_one(
        {"user_id": user_id},
        {"$pull": {"product_ids": product_id}, "$set": {"updated_at": datetime.utcnow()}},
        upsert=True
    )
    return await get_wishlist(user_id)

from app.models import OrderCreateInput

def helper_order(order) -> dict:
    if not order:
        return {}
    order["_id"] = str(order["_id"])
    if "items" in order and isinstance(order["items"], list):
        skus = []
        for item in order["items"]:
            sku_val = (item.get("sku") or item.get("SKU") or "").strip()
            item["sku"] = sku_val
            item["SKU"] = sku_val
            if sku_val and sku_val not in skus:
                skus.append(sku_val)
        if not order.get("skus"):
            order["skus"] = skus
        if not order.get("sku_summary"):
            order["sku_summary"] = ", ".join(skus)
    else:
        if not order.get("skus"):
            order["skus"] = []
        if not order.get("sku_summary"):
            order["sku_summary"] = ""
    if "applied_offers" not in order or order["applied_offers"] is None:
        order["applied_offers"] = []
    order["is_prepared"] = bool(order.get("is_prepared", False))
    return order

async def enrich_order_items_sku(db, items: list) -> list:
    if not items or not isinstance(items, list):
        return items
    for item in items:
        if not item.get("sku"):
            sku_found = item.get("SKU") or ""
            if not sku_found:
                p_id = item.get("product_id")
                prod = None
                if p_id and ObjectId.is_valid(p_id):
                    prod = await db.products.find_one({"_id": ObjectId(p_id)})
                if not prod and p_id:
                    prod = await db.products.find_one({"slug": p_id})
                if not prod and item.get("title"):
                    prod = await db.products.find_one({"title": item["title"]})
                if prod:
                    sku_found = (prod.get("SKU") or prod.get("sku") or "").strip()
            item["sku"] = sku_found
            item["SKU"] = sku_found
    return items

async def create_order(user_id: str, order_data: OrderCreateInput) -> dict:
    db = get_database()
    order_dict = dump_model(order_data)
    order_dict["user_id"] = user_id

    # If email was not provided in order_data, fallback to registered user account email
    if not order_dict.get("email") and user_id and ObjectId.is_valid(user_id):
        user_doc = await db.users.find_one({"_id": ObjectId(user_id)})
        if user_doc and user_doc.get("email"):
            order_dict["email"] = user_doc["email"]

    # Automatically stamp SKU on each item and compute order-level comma-separated SKUs
    if "items" in order_dict and isinstance(order_dict["items"], list):
        await enrich_order_items_sku(db, order_dict["items"])
        skus = []
        for it in order_dict["items"]:
            s = (it.get("sku") or it.get("SKU") or "").strip()
            if s and s not in skus:
                skus.append(s)
        order_dict["skus"] = skus
        order_dict["sku_summary"] = ", ".join(skus)

        # Auto-detect applied offers if not explicitly supplied
        auto_offers = list(order_dict.get("applied_offers") or [])
        for it in order_dict["items"]:
            off = it.get("offer_applied")
            if off and off not in auto_offers:
                auto_offers.append(off)
            elif (it.get("is_free") or it.get("price") == 0) and not off:
                if "Free Item Promotion" not in auto_offers:
                    auto_offers.append("Free Item Promotion")
        if auto_offers:
            order_dict["applied_offers"] = auto_offers
    existing = await db.orders.find_one({"order_id": order_data.order_id})
    is_cod = (order_data.payment_method or "").lower() in ("cod", "cash on delivery", "cash_on_delivery")
    if existing:
        existing_uid = existing.get("user_id")
        if existing_uid and existing_uid != user_id:
            raise PermissionError("Cannot modify an order belonging to another account.")
        update_fields = {k: v for k, v in order_dict.items() if k not in ("_id", "created_at")}
        if "items" in update_fields and isinstance(update_fields["items"], list):
            await enrich_order_items_sku(db, update_fields["items"])
            skus = []
            for it in update_fields["items"]:
                s = (it.get("sku") or it.get("SKU") or "").strip()
                if s and s not in skus:
                    skus.append(s)
            update_fields["skus"] = skus
            update_fields["sku_summary"] = ", ".join(skus)
        # Only preserve "paid" if payment was already verified server-side on the existing order
        if existing.get("payment_status") == "paid":
            update_fields["payment_status"] = "paid"
            if existing.get("status") in ("Processing", "Paid", "Confirmed"):
                update_fields["status"] = existing.get("status")
        elif not is_cod:
            update_fields["payment_status"] = "pending"
            update_fields["status"] = "Pending Payment"
            
        update_fields["updated_at"] = datetime.utcnow()
        await db.orders.update_one({"_id": existing["_id"]}, {"$set": update_fields})
        updated = await db.orders.find_one({"_id": existing["_id"]})
        return helper_order(updated)

    # New orders cannot self-assert "paid" before Razorpay verification/webhook confirms payment
    if not is_cod:
        order_dict["payment_status"] = "pending"
        order_dict["status"] = "Pending Payment"

    order_dict["created_at"] = datetime.utcnow()
    result = await db.orders.insert_one(order_dict)
    new_order = await db.orders.find_one({"_id": result.inserted_id})
    return helper_order(new_order)

async def get_user_orders(user_id: str) -> List[dict]:
    db = get_database()
    cursor = db.orders.find({"user_id": user_id}).sort("created_at", -1)
    orders = []
    async for order in cursor:
        orders.append(helper_order(order))
    return orders

async def get_all_orders() -> List[dict]:
    db = get_database()
    cursor = db.orders.find({}).sort("created_at", -1)
    orders = []
    async for order in cursor:
        orders.append(helper_order(order))
    return orders

async def get_order_by_identifier(identifier: str) -> Optional[dict]:
    db = get_database()
    query = {
        "$or": [
            {"order_id": identifier},
            {"razorpay_order_id": identifier},
            {"receipt": identifier}
        ]
    }
    if ObjectId.is_valid(identifier):
        query["$or"].append({"_id": ObjectId(identifier)})
        
    order = await db.orders.find_one(query)
    return helper_order(order) if order else None

async def update_order_payment_status(
    identifier: str,
    payment_status: str,
    order_status: str,
    razorpay_payment_id: Optional[str] = None,
    razorpay_order_id: Optional[str] = None,
    failure_reason: Optional[str] = None
) -> Optional[dict]:
    db = get_database()
    order = await get_order_by_identifier(identifier)
    if not order:
        return None

    update_fields = {
        "payment_status": payment_status,
        "status": order_status,
        "updated_at": datetime.utcnow()
    }
    if razorpay_payment_id:
        update_fields["razorpay_payment_id"] = razorpay_payment_id
    if razorpay_order_id:
        update_fields["razorpay_order_id"] = razorpay_order_id
    if failure_reason:
        update_fields["failure_reason"] = failure_reason

    await db.orders.update_one(
        {"_id": ObjectId(order["_id"])},
        {"$set": update_fields}
    )
    updated = await db.orders.find_one({"_id": ObjectId(order["_id"])})
    return helper_order(updated) if updated else None

async def update_order_status_by_admin(
    order_id: str,
    new_status: Optional[str] = None,
    tracking_id: Optional[str] = None,
    courier_name: Optional[str] = None,
    notify_whatsapp: bool = False,
    is_prepared: Optional[bool] = None
) -> Optional[dict]:
    db = get_database()
    order = await get_order_by_identifier(order_id)
    if not order:
        return None

    update_fields = {
        "updated_at": datetime.utcnow()
    }
    if new_status:
        update_fields["status"] = new_status
        if new_status in ("Paid", "Processing", "Dispatched", "Shipped", "Delivered", "Confirmed"):
            if order.get("payment_status") != "paid":
                update_fields["payment_status"] = "paid"

    if tracking_id is not None:
        update_fields["tracking_id"] = tracking_id.strip()
    if courier_name is not None:
        update_fields["courier_name"] = courier_name.strip()
    if is_prepared is not None:
        update_fields["is_prepared"] = bool(is_prepared)
        update_fields["prepared_at"] = datetime.utcnow() if is_prepared else None

    await db.orders.update_one(
        {"_id": ObjectId(order["_id"])},
        {"$set": update_fields}
    )
    updated = await db.orders.find_one({"_id": ObjectId(order["_id"])})
    return helper_order(updated) if updated else None

async def set_order_prepared_status(order_id: str, is_prepared: bool) -> Optional[dict]:
    db = get_database()
    order = await get_order_by_identifier(order_id)
    if not order:
        return None
    update_fields = {
        "is_prepared": bool(is_prepared),
        "prepared_at": datetime.utcnow() if is_prepared else None,
        "updated_at": datetime.utcnow()
    }
    await db.orders.update_one(
        {"_id": ObjectId(order["_id"])},
        {"$set": update_fields}
    )
    updated = await db.orders.find_one({"_id": ObjectId(order["_id"])})
    return helper_order(updated) if updated else None

async def get_store_settings() -> dict:
    db = get_database()
    settings_doc = await db.settings.find_one({})
    if not settings_doc:
        default_settings = {
            "delivery_charge_threshold": 999.0,
            "delivery_charge": 70.0,
            "cod_fee": 40.0,
            "cod_enabled": True,
            "upi_enabled": True,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow()
        }
        result = await db.settings.insert_one(default_settings)
        default_settings["_id"] = str(result.inserted_id)
        return default_settings
    
    # Ensure fallback keys exist for legacy settings documents
    if "cod_fee" not in settings_doc:
        settings_doc["cod_fee"] = 40.0
    if "cod_enabled" not in settings_doc:
        settings_doc["cod_enabled"] = True
    if "upi_enabled" not in settings_doc:
        settings_doc["upi_enabled"] = True
        
    settings_doc["_id"] = str(settings_doc["_id"])
    return settings_doc


async def update_store_settings(settings_data: StoreSettings) -> dict:
    db = get_database()
    update_dict = dump_model(settings_data)
    update_dict["updated_at"] = datetime.utcnow()
    await db.settings.update_one(
        {},
        {"$set": update_dict},
        upsert=True
    )
    return await get_store_settings()

async def update_order_payment_link_info(order_id: str, short_url: str, razorpay_order_id: Optional[str] = None) -> Optional[dict]:
    db = get_database()
    update_fields = {"short_url": short_url, "payment_url": short_url, "updated_at": datetime.utcnow()}
    if razorpay_order_id:
        update_fields["razorpay_order_id"] = razorpay_order_id

    query = {"$or": [{"order_id": order_id}]}
    if ObjectId.is_valid(order_id):
        query["$or"].append({"_id": ObjectId(order_id)})

    res = await db.orders.find_one_and_update(
        query,
        {"$set": update_fields},
        return_document=True
    )
    return helper_order(res) if res else None


async def get_admin_users_list() -> List[dict]:
    """Fetch all registered customers with their order stats."""
    db = get_database()
    users_cursor = db.users.find({}).sort("created_at", -1)
    users_list = []

    async for user_doc in users_cursor:
        user_id_str = str(user_doc["_id"])
        user_phone = user_doc.get("phone", "")

        query_conditions = [{"user_id": user_id_str}]
        if user_phone:
            query_conditions.append({"phone": user_phone})
        
        orders_count = await db.orders.count_documents({"$or": query_conditions})

        users_list.append({
            "id": user_id_str,
            "name": user_doc.get("name") or "Customer",
            "phone": user_doc.get("phone") or "N/A",
            "email": user_doc.get("email") or "No Gmail linked",
            "role": user_doc.get("role", "customer"),
            "created_at": user_doc.get("created_at"),
            "total_orders": orders_count
        })

    return users_list


async def get_admin_analytics() -> dict:
    """Computes monthly earnings, financial year earnings, and monthly sales breakdown."""
    db = get_database()
    
    total_users = await db.users.count_documents({})
    total_orders = await db.orders.count_documents({})
    
    now = datetime.utcnow()
    current_month_start = datetime(now.year, now.month, 1)

    # In India, Financial Year starts April 1st
    fy_year = now.year if now.month >= 4 else now.year - 1
    fy_start = datetime(fy_year, 4, 1)

    orders_cursor = db.orders.find({})
    
    monthly_revenue = 0.0
    fy_revenue = 0.0

    monthly_chart_data = {
        "Jan": 0.0, "Feb": 0.0, "Mar": 0.0, "Apr": 0.0,
        "May": 0.0, "Jun": 0.0, "Jul": 0.0, "Aug": 0.0,
        "Sep": 0.0, "Oct": 0.0, "Nov": 0.0, "Dec": 0.0
    }

    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

    async for order in orders_cursor:
        status = (order.get("status") or "").lower()
        pay_status = (order.get("payment_status") or "").lower()
        
        # Revenue ONLY counts completed / captured payments (Excludes Pending Payment, Failed & Cancelled)
        is_paid = (
            pay_status == "paid" or 
            (status in ("paid", "processing", "dispatched", "shipped", "delivered", "confirmed") and pay_status != "pending" and pay_status != "failed")
        )
        if not is_paid:
            continue

        amount = float(order.get("grand_total") or 0.0)
        created_at = order.get("created_at") or now

        if isinstance(created_at, str):
            try:
                created_at = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
            except Exception:
                created_at = now
        
        if hasattr(created_at, 'tzinfo') and created_at.tzinfo is not None:
            created_at = created_at.replace(tzinfo=None)

        if created_at >= current_month_start:
            monthly_revenue += amount

        if created_at >= fy_start:
            fy_revenue += amount

        if created_at >= fy_start:
            m_idx = created_at.month - 1
            if 0 <= m_idx < 12:
                monthly_chart_data[month_names[m_idx]] += amount

    chart_list = [
        {"month": m, "revenue": round(val, 2)}
        for m, val in monthly_chart_data.items()
    ]

    return {
        "total_users": total_users,
        "total_orders": total_orders,
        "monthly_revenue": round(monthly_revenue, 2),
        "fy_revenue": round(fy_revenue, 2),
        "financial_year_label": f"FY {fy_year}-{fy_year + 1}",
        "monthly_chart": chart_list
    }


async def mark_whatsapp_sent(identifier: str) -> bool:
    """Atomically sets whatsapp_sent=True. Returns True ONLY if it was NOT previously sent."""
    db = get_database()
    query = {"$or": [{"order_id": identifier}, {"receipt": identifier}, {"razorpay_order_id": identifier}]}
    if ObjectId.is_valid(identifier):
        query["$or"].append({"_id": ObjectId(identifier)})
    res = await db.orders.update_one(
        {**query, "whatsapp_sent": {"$ne": True}},
        {"$set": {"whatsapp_sent": True}}
    )
    return res.modified_count > 0


async def mark_owner_whatsapp_sent(identifier: str) -> bool:
    """Atomically sets owner_whatsapp_sent=True. Returns True ONLY if not previously sent."""
    db = get_database()
    query = {"$or": [{"order_id": identifier}, {"receipt": identifier}, {"razorpay_order_id": identifier}]}
    if ObjectId.is_valid(identifier):
        query["$or"].append({"_id": ObjectId(identifier)})
    res = await db.orders.update_one(
        {**query, "owner_whatsapp_sent": {"$ne": True}},
        {"$set": {"owner_whatsapp_sent": True}}
    )
    return res.modified_count > 0


async def mark_email_sent(identifier: str) -> bool:
    """Atomically sets email_sent=True. Returns True ONLY if it was NOT previously sent."""
    db = get_database()
    query = {"$or": [{"order_id": identifier}, {"receipt": identifier}, {"razorpay_order_id": identifier}]}
    if ObjectId.is_valid(identifier):
        query["$or"].append({"_id": ObjectId(identifier)})
    res = await db.orders.update_one(
        {**query, "email_sent": {"$ne": True}},
        {"$set": {"email_sent": True}}
    )
    return res.modified_count > 0


async def get_all_products_for_sitemap() -> List[dict]:
    """Retrieve all published products for XML sitemap generation."""
    db = get_database()
    cursor = db.products.find(
        {"published": {"$ne": False}},
        {"slug": 1, "title": 1, "category": 1, "updated_at": 1, "created_at": 1}
    )
    products = await cursor.to_list(length=10000)
    result = []
    for p in products:
        slug = (p.get("slug") or str(p["_id"])).strip()
        if not slug:
            continue
        updated = p.get("updated_at") or p.get("created_at")
        date_str = ""
        if isinstance(updated, datetime):
            date_str = updated.strftime("%Y-%m-%d")
        elif isinstance(updated, str) and len(updated) >= 10:
            date_str = updated[:10]
        else:
            date_str = datetime.utcnow().strftime("%Y-%m-%d")
        result.append({
            "slug": slug,
            "title": p.get("title", ""),
            "category": p.get("category", ""),
            "lastmod": date_str
        })
    return result


# --- Customer Reviews Operations ---
def helper_review(review: dict) -> dict:
    return {
        "id": str(review["_id"]),
        "name": review.get("name", ""),
        "location": review.get("location", "India"),
        "product": review.get("product", ""),
        "badge": review.get("badge", "Verified DM"),
        "rating": int(review.get("rating", 5)),
        "short_review": review.get("short_review", ""),
        "image": review.get("image", ""),
        "created_at": review.get("created_at").isoformat() if isinstance(review.get("created_at"), datetime) else str(review.get("created_at") or "")
    }


async def get_reviews() -> List[dict]:
    db = get_database()
    if db is None:
        return []
    cursor = db.reviews.find().sort("created_at", -1)
    reviews = await cursor.to_list(length=100)
    return [helper_review(r) for r in reviews]


async def create_review(data: ReviewCreate) -> Optional[dict]:
    db = get_database()
    if db is None:
        return None
    rating_val = max(1, min(5, int(data.rating or 5)))
    doc = {
        "name": data.name.strip(),
        "location": (data.location or "India").strip(),
        "product": data.product.strip(),
        "badge": (data.badge or "Verified DM").strip(),
        "rating": rating_val,
        "short_review": data.short_review.strip(),
        "image": data.image.strip(),
        "created_at": datetime.utcnow(),
    }
    res = await db.reviews.insert_one(doc)
    created = await db.reviews.find_one({"_id": res.inserted_id})
    return helper_review(created) if created else None


async def delete_review(review_id: str) -> bool:
    db = get_database()
    if db is None:
        return False
    try:
        oid = ObjectId(review_id)
    except Exception:
        return False
    res = await db.reviews.delete_one({"_id": oid})
    return res.deleted_count > 0


# --- Verified-Buyer Product Reviews Operations ---
def helper_product_review(rev: dict) -> dict:
    created = rev.get("created_at")
    return {
        "id": str(rev["_id"]),
        "product_id": str(rev.get("product_id", "")),
        "product_slug": rev.get("product_slug", ""),
        "user_id": str(rev.get("user_id", "")),
        "author_name": rev.get("author_name") or "Verified Customer",
        "rating": int(rev.get("rating", 5)),
        "title": rev.get("title") or "",
        "comment": rev.get("comment") or "",
        "verified_purchase": bool(rev.get("verified_purchase", True)),
        "created_at": created.isoformat() if isinstance(created, datetime) else str(created or ""),
    }


async def find_product_doc(identifier: str) -> Optional[dict]:
    db = get_database()
    if db is None or not identifier:
        return None
    if ObjectId.is_valid(identifier):
        doc = await db.products.find_one({"_id": ObjectId(identifier)})
        if doc:
            return doc
    return await db.products.find_one({"slug": identifier})


async def has_user_purchased_product(user_id: str, product: dict) -> bool:
    """Return True only if user has a confirmed (paid or COD, non-cancelled) order containing this product."""
    db = get_database()
    if db is None or not user_id or not product:
        return False

    target_id = str(product.get("_id") or "")
    target_slug = (product.get("slug") or "").strip().lower()
    target_sku = (product.get("SKU") or product.get("sku") or "").strip().lower()
    target_title = (product.get("title") or "").strip().lower()

    cursor = db.orders.find({"user_id": str(user_id)})
    async for order in cursor:
        status_val = (order.get("status") or "").strip().lower()
        pay_status = (order.get("payment_status") or "").strip().lower()
        pay_method = (order.get("payment_method") or "").strip().lower()

        if status_val in ("pending payment", "cancelled", "failed"):
            continue
        is_cod = pay_method in ("cod", "cash on delivery", "cash_on_delivery")
        is_confirmed = pay_status == "paid" or is_cod or status_val in ("processing", "confirmed", "shipped", "delivered", "paid")
        if not is_confirmed:
            continue

        for item in order.get("items") or []:
            if not isinstance(item, dict):
                continue
            item_pid = str(item.get("product_id") or item.get("id") or item.get("_id") or "").strip()
            item_slug = (item.get("slug") or "").strip().lower()
            item_sku = (item.get("sku") or item.get("SKU") or "").strip().lower()
            item_title = (item.get("title") or "").strip().lower()

            if (target_id and item_pid == target_id) or (target_slug and (item_pid.lower() == target_slug or item_slug == target_slug)):
                return True
            if target_sku and item_sku == target_sku:
                return True
            if target_title and item_title == target_title:
                return True

    return False


async def get_product_reviews_bundle(identifier: str) -> dict:
    db = get_database()
    if db is None:
        return {"reviews": [], "avg_rating": 0.0, "review_count": 0}
    product = await find_product_doc(identifier)
    if not product:
        return {"reviews": [], "avg_rating": 0.0, "review_count": 0}

    pid_str = str(product["_id"])
    cursor = db.product_reviews.find({"product_id": pid_str}).sort("created_at", -1)
    docs = await cursor.to_list(length=200)
    reviews = [helper_product_review(r) for r in docs]
    count = len(reviews)
    avg = round(sum(r["rating"] for r in reviews) / count, 1) if count > 0 else 0.0
    return {"reviews": reviews, "avg_rating": avg, "review_count": count}


async def get_user_review_eligibility(user_id: str, identifier: str) -> dict:
    db = get_database()
    if db is None:
        return {"has_purchased": False, "can_review": False, "already_reviewed": False, "existing_review": None}
    product = await find_product_doc(identifier)
    if not product:
        return {"has_purchased": False, "can_review": False, "already_reviewed": False, "existing_review": None}

    purchased = await has_user_purchased_product(user_id, product)
    existing = await db.product_reviews.find_one({
        "product_id": str(product["_id"]),
        "user_id": str(user_id)
    })
    return {
        "has_purchased": purchased,
        "can_review": purchased,
        "already_reviewed": existing is not None,
        "existing_review": helper_product_review(existing) if existing else None
    }


async def save_verified_product_review(user: dict, identifier: str, payload: ProductReviewCreate) -> dict:
    db = get_database()
    if db is None:
        raise RuntimeError("Database unavailable")
    product = await find_product_doc(identifier)
    if not product:
        raise LookupError("Product not found")

    user_id = str(user["_id"])
    purchased = await has_user_purchased_product(user_id, product)
    if not purchased:
        raise PermissionError("Only customers who purchased this product can rate or review it.")

    pid_str = str(product["_id"])
    rating_val = max(1, min(5, int(payload.rating or 5)))
    clean_name = (user.get("name") or "").strip() or "Verified Customer"
    clean_title = (payload.title or "").strip()[:120]
    clean_comment = payload.comment.strip()[:1500]
    now = datetime.utcnow()

    existing = await db.product_reviews.find_one({"product_id": pid_str, "user_id": user_id})
    if existing:
        await db.product_reviews.update_one(
            {"_id": existing["_id"]},
            {"$set": {
                "author_name": clean_name,
                "rating": rating_val,
                "title": clean_title,
                "comment": clean_comment,
                "verified_purchase": True,
                "updated_at": now
            }}
        )
        saved = await db.product_reviews.find_one({"_id": existing["_id"]})
    else:
        res = await db.product_reviews.insert_one({
            "product_id": pid_str,
            "product_slug": product.get("slug") or "",
            "user_id": user_id,
            "author_name": clean_name,
            "rating": rating_val,
            "title": clean_title,
            "comment": clean_comment,
            "verified_purchase": True,
            "created_at": now,
            "updated_at": now
        })
        saved = await db.product_reviews.find_one({"_id": res.inserted_id})

    bundle = await get_product_reviews_bundle(pid_str)
    await db.products.update_one(
        {"_id": product["_id"]},
        {"$set": {"rating": bundle["avg_rating"], "review_count": bundle["review_count"]}}
    )
    return {
        "review": helper_product_review(saved),
        "avg_rating": bundle["avg_rating"],
        "review_count": bundle["review_count"]
    }



