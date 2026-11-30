"""Create the optional demo account using the standard registration contract."""

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from visionguard_api.models.user import User
from visionguard_api.schemas.auth import UserRegister
from visionguard_api.services.auth_service import auth_service


def seed_demo_user(db: Session, email: str, password: str) -> None:
    try:
        registration = UserRegister(gmail=email, password=password)
    except ValidationError:
        raise ValueError(
            "Demo seed credentials must meet the Gmail and password registration rules"
        ) from None

    try:
        auth_service.register_user(db, registration)
    except (HTTPException, IntegrityError):
        # Concurrent startup can create the same user after the registration lookup.
        db.rollback()
        if db.scalar(select(User.id).where(User.gmail == registration.gmail)) is None:
            raise
