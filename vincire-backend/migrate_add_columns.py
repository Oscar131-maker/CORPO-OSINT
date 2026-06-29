"""
migrate_add_columns.py — Adds 'logs' (JSON) and 'sector' (VARCHAR) columns
to the 'analyses' table if they don't already exist.

Run once after updating models.py:
    python migrate_add_columns.py
"""

import os
import asyncio
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), '.env'))

DATABASE_URL = os.getenv('DATABASE_URL', '')

MIGRATIONS = [
    "ALTER TABLE analyses ADD COLUMN IF NOT EXISTS logs JSON;",
    "ALTER TABLE analyses ADD COLUMN IF NOT EXISTS sector VARCHAR;",
]


async def run():
    import asyncpg

    # asyncpg uses plain postgres:// URLs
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
