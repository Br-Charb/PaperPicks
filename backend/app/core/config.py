import logging
import os
import sys
from pathlib import Path

from app.core.logging import InterceptHandler
from loguru import logger
from starlette.config import Config
from starlette.datastructures import Secret

config = Config(str(Path(__file__).resolve().parents[2] / ".env"))

API_PREFIX = "/api"
VERSION = "0.1.0"
DEBUG: bool = config("DEBUG", cast=bool, default=False)
MAX_CONNECTIONS_COUNT: int = config("MAX_CONNECTIONS_COUNT", cast=int, default=10)
MIN_CONNECTIONS_COUNT: int = config("MIN_CONNECTIONS_COUNT", cast=int, default=10)
SECRET_KEY: Secret = config("SECRET_KEY", cast=Secret,
    default="paperpicks-dev-secret-key-must-be-32-chars-long",
)
# Neon CLI writes its connection variables at the repository root.
project_root = Path(__file__).resolve().parents[3]
neon_env = project_root / ".env.local"
if not neon_env.exists():
    neon_env = project_root / ".env"
neon_config = Config(str(neon_env) if neon_env.exists() else None)
DATABASE_URL: str = neon_config(
    "DATABASE_URL", default=config("DATABASE_URL", default="sqlite:///./app.db")
)
# An explicit DATABASE_URL override (tests, demo, deployment) must not use a
# different database's direct URL from the local Neon file.
MIGRATION_DATABASE_URL: str = (
    config("DATABASE_URL_UNPOOLED", default=DATABASE_URL)
    if "DATABASE_URL" in os.environ
    else neon_config("DATABASE_URL_UNPOOLED", default=DATABASE_URL)
)
# Neon supplies standard URLs; explicitly select the driver installed by this app.
DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)
MIGRATION_DATABASE_URL = MIGRATION_DATABASE_URL.replace(
    "postgresql://", "postgresql+psycopg2://", 1
)
AUTH_COOKIE_NAME: str = config("AUTH_COOKIE_NAME", default="access_token")

PROJECT_NAME: str = config("PROJECT_NAME", default="PaperPicks")

# Configuration for loggin
LOGGING_LEVEL = logging.DEBUG if DEBUG else logging.INFO
logging.basicConfig(
    handlers=[InterceptHandler(level=LOGGING_LEVEL)], level=LOGGING_LEVEL
)
logger.configure(handlers=[{"sink": sys.stderr, "level": LOGGING_LEVEL}])

