import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Load environment variables
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is missing from .env")
    if DATABASE_URL.startswith("open_postgresql+pg8000://"):
    DATABASE_URL = DATABASE_URL.replace("open_postgresql+pg8000://", "postgresql+pg8000://", 1)
elif DATABASE_URL.startswith("open_postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("open_postgresql://", "postgresql://", 1)
elif DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

# Create database connection
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True
)

# Create database sessions
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False
)
