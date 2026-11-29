import logging

from fastapi import Depends, FastAPI, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.endpoints import balances, expenses, groups, settlements, simplify, users
from app.config import settings
from app.db import get_db
from app.errors import SplitterError, api_error_handler
from app.services.rate_limit import SlidingWindowLimiter

logger = logging.getLogger(__name__)

app = FastAPI(title="Expense Splitter API")
app.state.auth_limiter = SlidingWindowLimiter(settings.AUTH_RATE_LIMIT_MAX_KEYS)
app.add_exception_handler(SplitterError, api_error_handler)

app.include_router(users.router, prefix="/api/users", tags=["users"])
app.include_router(groups.router, prefix="/api/groups", tags=["groups"])
app.include_router(expenses.router, prefix="/api/groups", tags=["expenses"])
app.include_router(settlements.router, prefix="/api/groups", tags=["settlements"])
app.include_router(balances.router, prefix="/api/groups", tags=["balances"])
app.include_router(simplify.router, prefix="/api/groups", tags=["simplify"])


@app.get("/")
async def root():
    return {"message": "Welcome to Expense Splitter"}


@app.get("/health")
async def health_check():
    return {"status": "ok"}


@app.get("/ready")
async def readiness_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ready"}
    except SQLAlchemyError:
        logger.exception("Database readiness check failed")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "unready"},
        )
