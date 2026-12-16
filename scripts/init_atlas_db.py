"""Initialize banaokuch3d database collections, indexes, defaults, and optionally sync local MongoDB data to Atlas."""
import asyncio
from motor.motor_asyncio import AsyncIOMotorClient
from app.config import settings
from app.database import connect_to_mongo, close_mongo_connection, db_helper
from app import crud

REQUIRED_COLLECTIONS = [
    "carts",
    "orders",
    "otps",
    "products",
    "reviews",
    "sessions",
    "settings",
    "users",
    "wishlists",
]


async def init_and_sync_atlas() -> None:
    await connect_to_mongo()
    atlas_db = db_helper.db

    existing_cols = set(await atlas_db.list_collection_names())
    for col in REQUIRED_COLLECTIONS:
        if col not in existing_cols:
            await atlas_db.create_collection(col)

    # Attempt optional one-time sync from local MongoDB if running and populated
    try:
        local_client = AsyncIOMotorClient("mongodb://localhost:27017", serverSelectionTimeoutMS=2000)
        local_dbs = await local_client.list_database_names()
        if settings.DATABASE_NAME in local_dbs:
            local_db = local_client[settings.DATABASE_NAME]
            for col in REQUIRED_COLLECTIONS:
                docs = await local_db[col].find().to_list(length=5000)
                if not docs:
                    continue
                if col == "users":
                    # Avoid unique phone collision with a freshly-seeded admin doc
                    for doc in docs:
                        if doc.get("phone"):
                            await atlas_db.users.delete_many({
                                "phone": doc["phone"],
                                "_id": {"$ne": doc["_id"]},
                            })
                        if doc.get("email"):
                            await atlas_db.users.delete_many({
                                "email": doc["email"],
                                "_id": {"$ne": doc["_id"]},
                            })
                for doc in docs:
                    await atlas_db[col].replace_one({"_id": doc["_id"]}, doc, upsert=True)
                print(f"Synced {len(docs)} doc(s) -> {col}")
        local_client.close()
    except Exception as exc:
        print(f"Local MongoDB sync skipped: {exc}")

    # Ensure initial admin & store settings exist
    await crud.seed_initial_admin_user()
    await crud.get_store_settings()

    print(f"Atlas DB '{atlas_db.name}' initialized:")
    for col in sorted(await atlas_db.list_collection_names()):
        count = await atlas_db[col].count_documents({})
        print(f"  - {col}: {count} docs")

    await close_mongo_connection()


if __name__ == "__main__":
    asyncio.run(init_and_sync_atlas())
