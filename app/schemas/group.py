from datetime import datetime
from enum import Enum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.user import UserResponse


class GroupRole(str, Enum):
    ADMIN = "admin"
    MEMBER = "member"


class GroupCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)


class GroupMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    group_id: int
    user_id: int
    role: GroupRole
    joined_at: datetime
    # We might want to include the user details in a full response
    user: UserResponse | None = None


class GroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_by: int
    created_at: datetime
    members: list[GroupMemberResponse] = Field(default_factory=list)


class GroupMemberAdd(BaseModel):
    user_id: int | None = None
    email: str | None = None
    role: GroupRole = GroupRole.MEMBER

    @model_validator(mode="after")
    def require_one_selector(self) -> Self:
        if (self.user_id is None) == (self.email is None):
            raise ValueError("Provide exactly one of user_id or email")
        return self
