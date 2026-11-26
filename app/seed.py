import asyncio
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.database import AsyncSessionLocal, Base, engine
from app.models import FundiProfile, Skill, User, UserRole, VerificationStatus


SKILLS = {
    "Plumbing": "Water systems, pipe repairs, and plumbing installations.",
    "Electrical": "Domestic electrical installation and repairs.",
    "Masonry": "Brickwork, plastering, and concrete construction.",
    "Carpentry": "Furniture, cabinetry, doors, and woodwork.",
    "Welding": "Metal fabrication, gates, grills, and repairs.",
    "Painting": "Interior and exterior painting and finishing.",
    "Appliance Repair": "Repair and maintenance of household appliances.",
    "Cleaning": "Home and small-business cleaning services.",
}

SAMPLE_USERS = (
    {
        "phone": "+254700000001",
        "full_name": "Amina Njeri",
        "role": UserRole.CUSTOMER,
        "county": "Nairobi",
        "sub_county": "Westlands",
    },
    {
        "phone": "+254700000002",
        "full_name": "Brian Otieno",
        "role": UserRole.CUSTOMER,
        "county": "Kiambu",
        "sub_county": "Ruiru",
    },
    {
        "phone": "+254711111111",
        "full_name": "Peter Mwangi",
        "role": UserRole.FUNDI,
        "county": "Nairobi",
        "sub_county": "Kasarani",
    },
    {
        "phone": "+254722222222",
        "full_name": "Wanjiku Atieno",
        "role": UserRole.FUNDI,
        "county": "Kiambu",
        "sub_county": "Ruiru",
    },
)

SAMPLE_PROFILES = {
    "+254711111111": {
        "bio": "Experienced plumber and electrician serving Nairobi homes.",
        "experience_years": 8,
        "hourly_rate": Decimal("1200.00"),
        "latitude": -1.221,
        "longitude": 36.897,
        "verification_status": VerificationStatus.VERIFIED,
        "is_verified": True,
        "skills": ("Plumbing", "Electrical"),
    },
    "+254722222222": {
        "bio": "Carpenter and painter providing reliable residential repairs.",
        "experience_years": 6,
        "hourly_rate": Decimal("1000.00"),
        "latitude": -1.147,
        "longitude": 36.96,
        "verification_status": VerificationStatus.PENDING,
        "is_verified": False,
        "skills": ("Carpentry", "Painting", "Welding"),
    },
}


async def seed_data() -> None:
    """Create missing sample skills, customers, and fundi profiles."""

    settings = get_settings()
    if settings.app_env.lower() != "development":
        raise RuntimeError("Sample seeding is allowed only in development.")

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal.begin() as session:
        skills_by_name: dict[str, Skill] = {}
        for name, description in SKILLS.items():
            skill = await session.scalar(
                select(Skill).where(Skill.name == name)
            )
            if skill is None:
                skill = Skill(name=name, description=description)
                session.add(skill)
            else:
                skill.description = description
                skill.is_active = True
            skills_by_name[name] = skill

        users_by_phone: dict[str, User] = {}
        for user_data in SAMPLE_USERS:
            user = await session.scalar(
                select(User).where(User.phone == user_data["phone"])
            )
            if user is None:
                user = User(**user_data)
                session.add(user)
            elif user.role != user_data["role"]:
                raise RuntimeError(
                    f"Seed phone {user_data['phone']} belongs to a different role."
                )
            users_by_phone[user_data["phone"]] = user

        await session.flush()

        for phone, profile_data in SAMPLE_PROFILES.items():
            user = users_by_phone[phone]
            profile = await session.scalar(
                select(FundiProfile)
                .where(FundiProfile.user_id == user.id)
                .options(selectinload(FundiProfile.skills))
            )
            skill_names = profile_data["skills"]
            profile_fields = {
                key: value
                for key, value in profile_data.items()
                if key != "skills"
            }
            if profile is None:
                profile = FundiProfile(
                    user_id=user.id,
                    **profile_fields,
                )
                session.add(profile)
            else:
                for key, value in profile_fields.items():
                    setattr(profile, key, value)
            profile.skills = [skills_by_name[name] for name in skill_names]

    print("Seeded 8 skills, 2 sample customers, and 2 sample fundis.")


async def main() -> None:
    try:
        await seed_data()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
