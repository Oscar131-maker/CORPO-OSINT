"""
migrate_bulk_settings.py — Adds 'name' and 'email_sent' columns to bulk_jobs.
The user_settings table is created automatically by create_all on startup.

Run once after updating models.py:
    python migrate_bulk_settings.py
"""

import os
import asyncio
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), '.env'))

DATABASE_URL = os.getenv('DATABASE_URL', '')

MIGRATIONS = [
    "ALTER TABLE bulk_jobs ADD COLUMN IF NOT EXISTS name VARCHAR;",
    "ALTER TABLE bulk_jobs ADD COLUMN IF NOT EXISTS email_sent INTEGER DEFAULT 0;",
    # Backfill display name from filename where missing
    "UPDATE bulk_jobs SET name = filename WHERE name IS NULL;",
]


async def run():
    import asyncpg

    url = DATABASE_URL.replace('postgresql+asyncpg://', 'postgresql://')
    conn = await asyncpg.connect(url)
    try:
        for stmt in MIGRATIONS:
            print(f'Running: {stmt}')
            await conn.execute(stmt)
            print('  OK')
    finally:
        await conn.close()
    print('\nMigración completada.')


if __name__ == '__main__':
    asyncio.run(run())
