from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from visionguard_api.core.deps import get_current_user, get_db
from visionguard_api.models.user import User
from visionguard_api.schemas.auth import TokenResponse, UserLogin, UserOut, UserRegister
from visionguard_api.services.auth_service import auth_service

router = APIRouter()


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(user_in: UserRegister, db: Session = Depends(get_db)):
    """Register a new user account."""
    user = auth_service.register_user(db, user_in)
    return user


@router.post("/login", response_model=TokenResponse)
def login(login_in: UserLogin, db: Session = Depends(get_db)):
    """Sign in and obtain a JWT access token."""
    token = auth_service.authenticate_user(db, login_in)
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    """Get the current user account."""
    return current_user
