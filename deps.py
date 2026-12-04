"""FastAPI dependencies: DB session and current user."""
from __future__ import annotations

from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from auth_utils import token_fingerprint
from cache import is_token_revoked
from config import get_settings
from database import SessionLocal, User

oauth2 = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def decode_token_claims(token: str) -> dict:
    cfg = get_settings()
    cred_ex = HTTPException(
        status_code=401,
        detail="Invalid credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, cfg.secret_key, algorithms=["HS256"])
        email: str = payload.get("sub")
        if not email:
            raise cred_ex
    except JWTError:
        raise cred_ex
    if is_token_revoked(token_fingerprint(token, payload)):
        raise HTTPException(
            status_code=401,
            detail="Token has been revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


def get_current_user(token: str = Depends(oauth2), db: Session = Depends(get_db)) -> User:
    cred_ex = HTTPException(
        status_code=401,
        detail="Invalid credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = decode_token_claims(token)
    email = payload.get("sub")
    user = db.query(User).filter(User.email == email).first()
    if not user:
        raise cred_ex
    return user
