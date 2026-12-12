import os

from dotenv import load_dotenv

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_DIR = os.path.dirname(BACKEND_DIR)

load_dotenv(os.path.join(ROOT_DIR, ".env"))
load_dotenv()

BASE_DIR = ROOT_DIR
DB_PATH = os.path.join(ROOT_DIR, "chatbot.db")
FRONTEND_DIST_DIR = os.path.join(ROOT_DIR, "frontend", "dist")

CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]

JWT_ALGORITHM = "HS256"
JWT_EXPIRE_DAYS = 7
OTP_EXPIRE_MINUTES = 10


def get_database_url() -> str:
    """Return normalized PostgreSQL DATABASE_URL when configured, else empty string for SQLite."""
    url = os.getenv("DATABASE_URL", "").strip()
    if url.startswith("postgres://"):
        return "postgresql://" + url.removeprefix("postgres://")
    return url
