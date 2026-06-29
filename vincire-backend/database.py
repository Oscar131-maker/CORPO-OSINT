import os
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base, sessionmaker


def _normalise_db_url(url: str) -> tuple[str, str]:
    """
    Normalise a DATABASE_URL to the two drivers we need.
    Railway provides  postgres://...  or  postgresql://...
    We need:
      async  → postgresql+asyncpg://...
      sync   → postgresql+psycopg2://...
    """
    # Strip any existing driver suffix so we can re-apply cleanly
    base = (
        url
        .replace('postgresql+asyncpg://', 'postgresql://')
        .replace('postgresql+psycopg2://', 'postgresql://')
        .replace('postgres+asyncpg://', 'postgresql://')
        .replace('postgres+psycopg2://', 'postgresql://')
        .replace('postgres://', 'postgresql://')
    )
    async_url = base.replace('postgresql://', 'postgresql+asyncpg://', 1)
    sync_url  = base.replace('postgresql://', 'postgresql+psycopg2://', 1)
    return async_url, sync_url


_raw_url = os.getenv('DATABASE_URL', 'postgresql://user:password@localhost:5432/vincire')
DATABASE_URL, SYNC_DATABASE_URL = _normalise_db_url(_raw_url)

engine = create_async_engine(DATABASE_URL, future=True, echo=False)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

# ── Synchronous engine (used by background worker threads, e.g. bulk processor) ──
sync_engine = create_engine(SYNC_DATABASE_URL, future=True, echo=False, pool_pre_ping=True)
SyncSessionLocal = sessionmaker(bind=sync_engine, expire_on_commit=False)

Base = declarative_base()

async def get_db():
    async with SessionLocal() as db:
        try:
            yield db
        finally:
            await db.close()
