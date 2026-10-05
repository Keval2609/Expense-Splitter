from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, get_db
from app.models.group import Group, GroupMember
from app.models.user import User
from app.schemas.group import (
    GroupCreate,
    GroupMemberAdd,
    GroupMemberResponse,
    GroupResponse,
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
        group_id=new_group.id, user_id=current_user.id, role="admin"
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
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of this group"
        )

    group = (
        db.query(Group)
        .options(joinedload(Group.members).joinedload(GroupMember.user))
        .filter(Group.id == group_id)
        .first()
    )

    if not group:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Group not found"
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
            GroupMember.role == "admin",
        )
        .first()
    )

    if not admin_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Only admins can add members"
        )

    # Find user to add by user_id or email
    if member_in.user_id is not None:
        user_to_add = db.query(User).filter(User.id == member_in.user_id).first()
        if not user_to_add:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found",
            )
    elif member_in.email is not None:
        user_to_add = db.query(User).filter(User.email == member_in.email).first()
        if not user_to_add:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User with this email not found",
            )
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide user_id or email",
        )

    # Check if already a member
    existing = (
        db.query(GroupMember)
        .filter(GroupMember.group_id == group_id, GroupMember.user_id == user_to_add.id)
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="User is already a member"
        )

    new_member = GroupMember(
        group_id=group_id, user_id=user_to_add.id, role=member_in.role
    )
    db.add(new_member)
    db.commit()
    db.refresh(new_member)

    return new_member
