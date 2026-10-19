from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, get_db
from app.config import settings
from app.models.expense import Expense, ExpenseSplit
from app.models.settlement import Settlement
from app.models.user import User
from app.schemas.user import (
    TokenResponse,
    UserCreate,
    UserRegistrationResponse,
    UserResponse,
    UserTransactionItem,
    UserUpdate,
)
from app.services.auth import create_access_token, hash_password, verify_password

router = APIRouter()


@router.post(
    "/register",
    response_model=UserRegistrationResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(user_in: UserCreate, db: Session = Depends(get_db)):
    # Check if email exists
    existing_user = db.query(User).filter(User.email == user_in.email).first()

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User with this email already exists",
        )

    # Hash password
    hashed_password = hash_password(user_in.password)

    # Create user
    new_user = User(
        display_name=user_in.display_name,
        email=user_in.email,
        password_hash=hashed_password,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": str(new_user.id)}, expires_delta=access_token_expires
    )

    return {
        "id": new_user.id,
        "display_name": new_user.display_name,
        "email": new_user.email,
        "created_at": new_user.created_at,
        "access_token": access_token,
    }


@router.post("/login", response_model=TokenResponse)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)
):
    # Authenticate user
    # OAuth2 password flow expects 'username' in the form, but it could be the email.
    user = db.query(User).filter(User.email == form_data.username).first()

    if not user or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Create access token
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": str(user.id)}, expires_delta=access_token_expires
    )

    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/me", response_model=UserResponse)
def read_users_me(current_user: User = Depends(get_current_user)):
    return current_user


@router.patch("/me", response_model=UserResponse)
def update_user_me(
    user_in: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if user_in.display_name is not None:
        current_user.display_name = user_in.display_name
    if user_in.password is not None:
        current_user.password_hash = hash_password(user_in.password)

    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    return current_user


@router.get("/me/transactions", response_model=list[UserTransactionItem])
def get_my_transactions(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = []

    # 1. Expenses where user is payer or participant
    participant_expense_ids = (
        db.query(ExpenseSplit.expense_id)
        .filter(ExpenseSplit.user_id == current_user.id)
        .scalar_subquery()
    )

    expenses = (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(
            (Expense.payer_id == current_user.id)
            | (Expense.id.in_(participant_expense_ids))
        )
        .all()
    )

    for exp in expenses:
        sign = 1 if exp.kind == "expense" else -1
        paid = exp.amount_minor if exp.payer_id == current_user.id else 0
        share = 0
        for s in exp.splits:
            if s.user_id == current_user.id:
                share = s.share_minor
                break
        net_impact = (paid - share) * sign

        items.append(
            {
                "id": exp.id,
                "kind": exp.kind,
                "group_id": exp.group_id,
                "description": exp.description,
                "amount_minor": exp.amount_minor,
                "user_net_impact_minor": net_impact,
                "created_at": exp.created_at,
            }
        )

    # 2. Settlements where user is from_user or to_user
    settlements = (
        db.query(Settlement)
        .filter(
            (Settlement.from_user == current_user.id)
            | (Settlement.to_user == current_user.id)
        )
        .all()
    )

    for st in settlements:
        if st.from_user == current_user.id:
            net_impact = st.amount_minor
            desc = f"Settlement paid to user {st.to_user}"
        else:
            net_impact = -st.amount_minor
            desc = f"Settlement received from user {st.from_user}"

        items.append(
            {
                "id": st.id,
                "kind": "settlement",
                "group_id": st.group_id,
                "description": desc,
                "amount_minor": st.amount_minor,
                "user_net_impact_minor": net_impact,
                "created_at": st.created_at,
            }
        )

    # Sort chronologically descending
    items.sort(key=lambda x: x["created_at"], reverse=True)

    return items[offset : offset + limit]


