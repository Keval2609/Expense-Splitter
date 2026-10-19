from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr


class UserCreate(BaseModel):
    display_name: str
    email: EmailStr
    password: str


class UserUpdate(BaseModel):
    display_name: str | None = None
    password: str | None = None



class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    display_name: str
    email: str
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserRegistrationResponse(UserResponse):
    access_token: str
