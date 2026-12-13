import os
import re


def check_production():
    if not (os.getenv("RAILWAY_PROJECT_ID") or os.getenv("APP_ENV") == "production"):
        return
    if not os.getenv("DATABASE_URL", "").startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
        raise RuntimeError("Production requires a PostgreSQL DATABASE_URL")
    if len(os.getenv("SECRET_KEY", "").strip()) < 32 or os.getenv("SEED_DEMO") == "1":
        raise RuntimeError("Set a random SECRET_KEY of at least 32 characters and disable SEED_DEMO")
    pins = [os.getenv(key, "") for key in ("OWNER_PIN", "HELPER_PIN")]
    if pins[0] == pins[1] or not all(re.fullmatch(r"[0-9]{6,12}", pin) for pin in pins):
        raise RuntimeError("Use different 6–12 digit OWNER_PIN and HELPER_PIN values")
