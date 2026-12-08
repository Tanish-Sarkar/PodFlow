"""Inspect or retry pending private-object deletions."""

import argparse
import asyncio
import os
import sys

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from podflow.storage.reconcile import retry_pending_deletions


async def run(database_url: str, authorization: str, apply: bool, limit: int) -> None:
    if database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    engine = create_async_engine(database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine)
    try:
        async with sessions.begin() as db:
            result = await retry_pending_deletions(db, authorization, apply=apply, limit=limit)
        print(result)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="retry eligible Storage deletions")
    parser.add_argument("--limit", type=int, default=20, help="maximum pending records to inspect")
    args = parser.parse_args()
    database_url = os.getenv("PODFLOW_RECOVERY_DATABASE_URL")
    token = os.getenv("PODFLOW_RECOVERY_STORAGE_TOKEN")
    if not database_url or (args.apply and not token):
        parser.error("recovery database URL and, for --apply, Storage token must be configured")
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(run(database_url, f"Bearer {token}" if token else "", args.apply, args.limit))


if __name__ == "__main__":
    main()
