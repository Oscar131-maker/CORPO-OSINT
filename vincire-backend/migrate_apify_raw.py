"""
migrate_apify_raw.py — Adds 'apify_raw' (JSON) column to analyses table.

Run once:
    python migrate_apify_raw.py
"""

import os
import asyncio
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), '.env'))

DATABASE_URL = os.getenv('DATABASE_URL', '')

MIGRATIONS = [
    "ALTER TABLE analyses ADD COLUMN IF NOT EXISTS apify_raw JSON;",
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
