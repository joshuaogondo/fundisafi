"""Apply additive database updates for the current model version."""

import asyncio

from sqlalchemy import text

from app.database import engine
from app.models import FundiProfile


async def upgrade() -> None:
    """Create missing tables and add fundi verification/availability columns."""

    async with engine.begin() as connection:
        await connection.run_sync(FundiProfile.__table__.metadata.create_all)

    async with engine.begin() as connection:
        await connection.execute(
            text(
                "ALTER TYPE verification_status "
                "ADD VALUE IF NOT EXISTS 'UNVERIFIED'"
            )
        )

    async with engine.begin() as connection:
        await connection.execute(
            text(
                """
                ALTER TABLE fundi_profiles
                    ADD COLUMN IF NOT EXISTS national_id_number VARCHAR(50),
                    ADD COLUMN IF NOT EXISTS certificate_url VARCHAR(2048),
                    ADD COLUMN IF NOT EXISTS is_verified BOOLEAN
                        NOT NULL DEFAULT FALSE,
                    ADD COLUMN IF NOT EXISTS is_available BOOLEAN
                        NOT NULL DEFAULT TRUE
                """
            )
        )
        await connection.execute(
            text(
                """
                UPDATE fundi_profiles
                SET is_verified = (verification_status = 'VERIFIED')
                """
            )
        )
        await connection.execute(
            text(
                """
                ALTER TABLE fundi_profiles
                ALTER COLUMN verification_status SET DEFAULT 'UNVERIFIED'
                """
            )
        )


async def main() -> None:
    try:
        await upgrade()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
