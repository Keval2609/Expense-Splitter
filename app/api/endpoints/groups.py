from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, get_db
from app.errors import SplitterError
from app.models.group import Group, GroupMember
from app.models.user import User
from app.schemas.group import (
    GroupCreate,
    GroupMemberAdd,
    GroupMemberResponse,
    GroupResponse,
    GroupRole,
)

router = APIRouter()


@router.post("", response_model=GroupResponse, status_code=status.HTTP_201_CREATED)
def create_group(
    group_in: GroupCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    new_group = Group(name=group_in.name, created_by=current_user.id)
    db.add(new_group)
    db.commit()
    db.refresh(new_group)

    # Add creator as admin member
    admin_member = GroupMember(
        group_id=new_group.id, user_id=current_user.id, role=GroupRole.ADMIN.value
    )
    db.add(admin_member)
    db.commit()

    # Refetch with members
    group = (
        db.query(Group)
        .options(joinedload(Group.members).joinedload(GroupMember.user))
        .filter(Group.id == new_group.id)
        .first()
    )
    return group


@router.get("", response_model=list[GroupResponse])
def get_user_groups(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    # Get all groups where user is a member
    groups = (
        db.query(Group)
        .join(GroupMember)
        .options(joinedload(Group.members).joinedload(GroupMember.user))
        .filter(GroupMember.user_id == current_user.id)
        .all()
    )
    return groups


@router.get("/{group_id}", response_model=GroupResponse)
def get_group(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Check if user is in the group
    member = (
        db.query(GroupMember)
        .filter(
            GroupMember.group_id == group_id, GroupMember.user_id == current_user.id
        )
        .first()
    )

    if not member:
        raise SplitterError(
            code="NOT_GROUP_MEMBER",
            message="Not a member of this group",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    group = (
        db.query(Group)
        .options(joinedload(Group.members).joinedload(GroupMember.user))
        .filter(Group.id == group_id)
        .first()
    )

    if not group:
        raise SplitterError(
            code="GROUP_NOT_FOUND",
            message="Group not found",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    return group


@router.post(
    "/{group_id}/members",
    response_model=GroupMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_group_member(
    group_id: int,
    member_in: GroupMemberAdd,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Check if group exists and user is admin
    admin_member = (
        db.query(GroupMember)
        .filter(
            GroupMember.group_id == group_id,
            GroupMember.user_id == current_user.id,
            GroupMember.role == GroupRole.ADMIN.value,
        )
        .first()
    )

    if not admin_member:
        raise SplitterError(
            code="GROUP_ADMIN_REQUIRED",
            message="Only admins can add members",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    # Find user to add by user_id or email
    if member_in.user_id is not None:
        user_to_add = db.query(User).filter(User.id == member_in.user_id).first()
        if not user_to_add:
            raise SplitterError(
                code="USER_NOT_FOUND",
                message="User not found",
                status_code=status.HTTP_404_NOT_FOUND,
            )
    elif member_in.email is not None:
        normalized_email = member_in.email.strip().lower()
        user_to_add = db.query(User).filter(User.email == normalized_email).first()
        if not user_to_add:
            raise SplitterError(
                code="USER_NOT_FOUND",
                message="User with this email not found",
                status_code=status.HTTP_404_NOT_FOUND,
            )
    else:
        raise SplitterError(
            code="INVALID_MEMBER_REQUEST",
            message="Provide user_id or email",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    # Check if already a member
    existing = (
        db.query(GroupMember)
        .filter(GroupMember.group_id == group_id, GroupMember.user_id == user_to_add.id)
        .first()
    )

    if existing:
        raise SplitterError(
            code="ALREADY_GROUP_MEMBER",
            message="User is already a member",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    new_member = GroupMember(
        group_id=group_id, user_id=user_to_add.id, role=member_in.role.value
    )
    db.add(new_member)
    db.commit()
    db.refresh(new_member)

    return new_member
