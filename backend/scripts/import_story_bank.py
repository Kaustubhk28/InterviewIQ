"""
Import a story bank seed file into the stories table (Stage 2, Evening 2).

Usage from the backend dir (or /app inside the container):
    python scripts/import_story_bank.py --file seed_data/draft2_story_bank.json

Idempotent for one (user, source) pair: existing rows with the same source
are replaced so re-running the import never duplicates stories.
"""

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy.future import select  # noqa: E402

from app.database import async_session_factory  # noqa: E402
from app.models.story import Story  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.story_service import load_story_bank, to_story_kwargs  # noqa: E402


async def import_story_bank(seed_file: Path, user_email: str, source: str) -> int:
    data = load_story_bank(seed_file)
    async with async_session_factory() as db:
        user = (await db.execute(select(User).where(User.email == user_email))).scalar_one_or_none()
        if user is None:
            raise SystemExit(f"No user found with email {user_email!r}")

        existing = (
            (await db.execute(select(Story).where(Story.user_id == user.id, Story.source == source))).scalars().all()
        )
        for row in existing:
            await db.delete(row)

        for entry in data["stories"]:
            db.add(Story(**to_story_kwargs(entry, user.id, source)))
        await db.commit()
        return len(data["stories"])


def main() -> None:
    parser = argparse.ArgumentParser(description="Import a story bank JSON seed file.")
    parser.add_argument("--file", default="seed_data/draft2_story_bank.json", help="Seed file path")
    parser.add_argument("--user-email", default="kaustubh@test.com", help="Owner of the stories")
    parser.add_argument("--source", default="draft2", help="Source label stored on each story")
    args = parser.parse_args()

    seed_file = Path(args.file)
    if not seed_file.is_absolute():
        seed_file = BACKEND_ROOT / seed_file
    count = asyncio.run(import_story_bank(seed_file, args.user_email, args.source))
    print(f"Imported {count} stories from {seed_file.name} for {args.user_email} (source={args.source})")


if __name__ == "__main__":
    main()
