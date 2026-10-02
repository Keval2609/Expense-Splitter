from pydantic import BaseModel, ConfigDict
from datetime import datetime
from typing import List, Optional
from app.schemas.user import UserResponse

class GroupCreate(BaseModel):
    name: str

class GroupMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    group_id: int
    user_id: int
    role: str
    joined_at: datetime
    # We might want to include the user details in a full response
    user: Optional[UserResponse] = None

class GroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_by: int
    created_at: datetime
    members: Optional[List[GroupMemberResponse]] = []

class GroupMemberAdd(BaseModel):
    email: str
    role: str = "member"
