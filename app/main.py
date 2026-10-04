from fastapi import FastAPI, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from .db import get_db
from app.api.endpoints import users, groups, expenses, settlements, balances, simplify
from app.errors import SplitterError, api_error_handler

app = FastAPI(title="Expense Splitter API")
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
    except Exception as e:
        return {"status": "unready", "detail": str(e)}