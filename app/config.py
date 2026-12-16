import os
import logging
from dotenv import load_dotenv

# Load env variables
load_dotenv(override=True)

logger = logging.getLogger("banaokuch3d.config")

class Settings:
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "production").lower()
    IS_PROD: bool = ENVIRONMENT == "production"

    MONGODB_URI: str = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
    DATABASE_NAME: str = os.getenv("DATABASE_NAME", "banaokuch3d")
    PORT: int = int(os.getenv("PORT", "8000"))
    HOST: str = os.getenv("HOST", "0.0.0.0")

    # Security & Admin Configurations
    ADMIN_SECRET_KEY: str = os.getenv("ADMIN_SECRET_KEY", "")
    ADMIN_EMAIL: str = os.getenv("ADMIN_EMAIL", "admin@banaokuch3d.com").strip().lower()
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "")
    ADMIN_PHONE: str = os.getenv("ADMIN_PHONE", "9999999999").strip()

    # Razorpay Configurations
    RAZORPAY_KEY_ID: str = os.getenv("RAZORPAY_KEY_ID", "")
    RAZORPAY_KEY_SECRET: str = os.getenv("RAZORPAY_KEY_SECRET", "")
    RAZORPAY_WEBHOOK_SECRET: str = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")

    # Storage (Cloudflare R2)
    R2_ACCOUNT_ID: str = os.getenv("R2_ACCOUNT_ID", "")
    R2_ACCESS_KEY_ID: str = os.getenv("R2_ACCESS_KEY_ID", "")
    R2_SECRET_ACCESS_KEY: str = os.getenv("R2_SECRET_ACCESS_KEY", "")
    R2_BUCKET_NAME: str = os.getenv("R2_BUCKET_NAME", "banaokuch3d-storage")
    R2_PUBLIC_DOMAIN: str = os.getenv("R2_PUBLIC_DOMAIN", "")

    # Documentation toggle
    ENABLE_DOCS: bool = os.getenv("ENABLE_DOCS", "false").lower() in ("true", "1", "yes")

    def validate_production_config(self):
        """Audit production environment configurations on server startup."""
        if not self.IS_PROD:
            logger.info("Running in DEVELOPMENT mode.")
            return

        logger.info("Running in PRODUCTION mode. Performing security configuration audit...")
        missing_critical = []
        if not self.MONGODB_URI or "localhost" in self.MONGODB_URI:
            missing_critical.append("MONGODB_URI (Production MongoDB Atlas connection)")
        if not self.RAZORPAY_KEY_ID or not self.RAZORPAY_KEY_SECRET:
            missing_critical.append("RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET")
        if not self.RAZORPAY_WEBHOOK_SECRET:
            missing_critical.append("RAZORPAY_WEBHOOK_SECRET")

        if missing_critical:
            logger.warning(
                f"[SECURITY AUDIT WARNING] Missing or unconfigured production variables: {', '.join(missing_critical)}. "
                "Ensure these are set in your Render dashboard environment variables."
            )
        else:
            logger.info("[SECURITY AUDIT] All core production variables successfully verified.")

settings = Settings()
