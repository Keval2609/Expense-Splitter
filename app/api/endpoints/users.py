from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import String, case, cast, func, literal, or_, select, union_all
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.api.rate_limit import limit_login, limit_registration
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
    dependencies=[Depends(limit_registration)],
    responses={
        429: {"description": "Too many requests"},
        503: {"description": "Authentication temporarily unavailable"},
    },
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
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.query(User).filter(User.email == user_in.email).first() is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User with this email already exists",
            )
        raise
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


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(limit_login)],
    responses={
        429: {"description": "Too many requests"},
        503: {"description": "Authentication temporarily unavailable"},
    },
)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)
):
    # Authenticate user
    # OAuth2 password flow expects 'username' in the form, but it could be the email.
    user = (
        db.query(User).filter(User.email == form_data.username.strip().lower()).first()
    )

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
    user_share = (
        select(ExpenseSplit.share_minor)
        .where(
            ExpenseSplit.expense_id == Expense.id,
            ExpenseSplit.user_id == current_user.id,
        )
        .scalar_subquery()
    )
    expense_net_impact = (
        case((Expense.payer_id == current_user.id, Expense.amount_minor), else_=0)
        - func.coalesce(user_share, 0)
    ) * case((Expense.kind == "expense", 1), else_=-1)
    expenses = select(
        Expense.id.label("id"),
        Expense.kind.label("kind"),
        Expense.group_id.label("group_id"),
        Expense.description.label("description"),
        Expense.amount_minor.label("amount_minor"),
        expense_net_impact.label("user_net_impact_minor"),
        Expense.created_at.label("created_at"),
    ).where(
        or_(
            Expense.payer_id == current_user.id,
            Expense.id.in_(
                select(ExpenseSplit.expense_id).where(
                    ExpenseSplit.user_id == current_user.id
                )
            ),
        )
    )
    settlement_description = case(
        (
            Settlement.from_user == current_user.id,
            literal("Settlement paid to user ") + cast(Settlement.to_user, String),
        ),
        else_=literal("Settlement received from user ")
        + cast(Settlement.from_user, String),
    )
    settlements = select(
        Settlement.id.label("id"),
        literal("settlement").label("kind"),
        Settlement.group_id.label("group_id"),
        settlement_description.label("description"),
        Settlement.amount_minor.label("amount_minor"),
        case(
            (Settlement.from_user == current_user.id, Settlement.amount_minor),
            else_=-Settlement.amount_minor,
        ).label("user_net_impact_minor"),
        Settlement.created_at.label("created_at"),
    ).where(
        or_(
            Settlement.from_user == current_user.id,
            Settlement.to_user == current_user.id,
        )
    )
    transactions = union_all(expenses, settlements).subquery()
    rows = db.execute(
        select(transactions)
        .order_by(
            transactions.c.created_at.desc(),
            transactions.c.kind.asc(),
            transactions.c.id.desc(),
        )
        .offset(offset)
        .limit(limit)
    ).all()
    return [dict(row._mapping) for row in rows]
