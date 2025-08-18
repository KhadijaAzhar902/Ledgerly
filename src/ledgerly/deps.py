"""FastAPI dependencies: database session and the signed-in user."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.db import get_session
from ledgerly.models import User
from ledgerly.models.base import Base
from ledgerly.security import TokenError, decode_token

oauth2 = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)

SessionDep = Annotated[AsyncSession, Depends(get_session)]

UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not signed in",
    headers={"WWW-Authenticate": "Bearer"},
)


async def user_from_token(session: AsyncSession, token: str | None) -> User:
    if not token:
        raise UNAUTHORIZED
    try:
        user_id = int(decode_token(token, "access"))
    except (TokenError, ValueError) as exc:
        raise UNAUTHORIZED from exc
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise UNAUTHORIZED
    return user


async def get_current_user(
    request: Request, session: SessionDep, token: Annotated[str | None, Depends(oauth2)]
) -> User:
    # The API uses a Bearer header; the web dashboard uses an HTTP-only cookie.
    return await user_from_token(session, token or request.cookies.get("access_token"))


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_owned[M: Base](session: AsyncSession, model: type[M], obj_id: int, user: User) -> M:
    """Load a row by id, returning 404 if it does not exist or belongs to someone else."""
    obj = await session.get(model, obj_id)
    if obj is None or getattr(obj, "user_id", None) != user.id:
        raise HTTPException(status_code=404, detail=f"{model.__name__} not found")
    return obj
