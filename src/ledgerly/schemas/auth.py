from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from ledgerly.schemas.common import ORMModel


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=120)
    base_currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")


class UserOut(ORMModel):
    id: int
    email: str
    full_name: str
    base_currency: str
    created_at: datetime


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=120)
    base_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)
