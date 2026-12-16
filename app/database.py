import os
import logging
from motor.motor_asyncio import AsyncIOMotorClient
from app.config import settings

logger = logging.getLogger(__name__)

# --- Termux/Android DNS Fix ---
# Termux lacks system DNS resolution for mongodb+srv:// SRV lookups & PyMongo shard hosts.
# Pre-configure dnspython resolver with Google & Cloudflare Public DNS.
try:
    import dns.resolver
    resolver = dns.resolver.Resolver(configure=False)
    resolver.nameservers = ["8.8.8.8", "8.8.4.4", "1.1.1.1"]
    dns.resolver.default_resolver = resolver
    logger.info("Termux DNS fix applied: using Google/Cloudflare public DNS servers (8.8.8.8, 1.1.1.1).")
except Exception as e:
    logger.warning(f"Could not apply dnspython Termux DNS fix: {e}")


class Database:
    client: AsyncIOMotorClient = None
    db = None

db_helper = Database()

async def connect_to_mongo():
    logger.info(f"Connecting to MongoDB ('{settings.DATABASE_NAME}') with Motor Async Connection Pooling...")
    client_kwargs = {
        "maxPoolSize": 50,
        "minPoolSize": 5,
        "maxIdleTimeMS": 45000,
        "serverSelectionTimeoutMS": 8000,
    }
    if "mongodb+srv://" in settings.MONGODB_URI or "ssl=true" in settings.MONGODB_URI.lower():
        try:
            import certifi
            client_kwargs["tlsCAFile"] = certifi.where()
            logger.info("Configured certifi CA bundle for secure MongoDB Atlas TLS connection.")
        except Exception as e:
            logger.warning(f"Could not load certifi CA bundle: {e}")

    db_helper.client = AsyncIOMotorClient(
        settings.MONGODB_URI,
        **client_kwargs
    )
    db_helper.db = db_helper.client[settings.DATABASE_NAME]
    try:
        # Build indexes for max performance & ultra-fast queries (under 10ms)
        # Orders Collection Indexes
        await db_helper.db.orders.create_index("order_id", unique=True, sparse=True)
        await db_helper.db.orders.create_index("payment_status")
        await db_helper.db.orders.create_index("phone")
        await db_helper.db.orders.create_index("user_id")
        await db_helper.db.orders.create_index("skus", sparse=True)
        await db_helper.db.orders.create_index("sku_summary", sparse=True)

        # Products Collection Indexes
        await db_helper.db.products.create_index("slug", unique=True, sparse=True)
        await db_helper.db.products.create_index("SKU", sparse=True)
        await db_helper.db.products.create_index("category")
        await db_helper.db.products.create_index([("published", 1), ("pinned_to_top", -1), ("created_at", -1)])

        # Users Collection Indexes
        await db_helper.db.users.create_index("phone", unique=True, sparse=True)
        await db_helper.db.users.create_index("session_token", sparse=True)

        # OTPs TTL Index (Automatic Expiration)
        await db_helper.db.otps.create_index("expires_at", expireAfterSeconds=0)

        # Reviews, Sessions, Carts, Wishlists, Settings Indexes
        await db_helper.db.reviews.create_index([("created_at", -1)])
        await db_helper.db.sessions.create_index("token", unique=True, sparse=True)
        await db_helper.db.carts.create_index("user_id", unique=True, sparse=True)
        await db_helper.db.wishlists.create_index("user_id", unique=True, sparse=True)

        logger.info("MongoDB collection indexes verified & created successfully.")
    except Exception as e:
        logger.warning(f"Index creation note: {e}")
    logger.info("Connected to MongoDB!")

async def close_mongo_connection():
    logger.info("Closing MongoDB connection...")
    if db_helper.client:
        db_helper.client.close()
    logger.info("MongoDB connection closed!")

def get_database():
    return db_helper.db
