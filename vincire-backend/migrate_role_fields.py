"""
migrate_role_fields.py — Adds role_function and seniority columns, then
reclassifies all existing analyses using the updated sector_classifier
and new job_normalizer.

Run once:
    python migrate_role_fields.py
"""

import asyncio
import json
import os
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), '.env'))

DATABASE_URL = os.getenv('DATABASE_URL', '')


async def run():
    import asyncpg
    from sector_classifier import classify_sector
    from job_normalizer import normalize_job

    url = DATABASE_URL.replace('postgresql+asyncpg://', 'postgresql://')
    conn = await asyncpg.connect(url)

    try:
        # 1. Add columns if missing
        for stmt in [
            "ALTER TABLE analyses ADD COLUMN IF NOT EXISTS role_function VARCHAR;",
            "ALTER TABLE analyses ADD COLUMN IF NOT EXISTS seniority VARCHAR;",
        ]:
            print(f'DDL: {stmt}')
            await conn.execute(stmt)
            print('  OK')

        # 2. Load all analyses
        rows = await conn.fetch("SELECT id, person, sector FROM analyses")
        print(f'\nReclassifying {len(rows)} analyses...')

        updated = 0
        for row in rows:
            person = row['person']
            if isinstance(person, str):
                try:
                    person = json.loads(person)
                except Exception:
                    person = {}

            title    = person.get('title', '') or ''
            headline = person.get('headline', '') or ''
            company  = person.get('company', '') or ''

            # Reclassify sector (no company_profile available in DB, use empty)
            new_sector = classify_sector(
                title=title,
                headline=headline,
                company=company,
                about='',
                company_profile='',
            )

            # Normalize job
            job = normalize_job(title or headline)

            await conn.execute(
                """UPDATE analyses
                   SET sector=$1, role_function=$2, seniority=$3
                   WHERE id=$4""",
                new_sector,
                job['role_function'],
                job['seniority'],
                row['id'],
            )
            updated += 1
            if updated % 10 == 0:
                print(f'  {updated}/{len(rows)} done...')

        print(f'\n✓ Migración completada: {updated} análisis reclasificados.')

    finally:
        await conn.close()


if __name__ == '__main__':
    asyncio.run(run())
