import sys
import uuid
import random
from sqlalchemy.orm import Session
from app.db import SessionLocal
from app.models.user import User
from app.models.group import Group, GroupMember
from app.models.expense import Expense, ExpenseSplit
from app.models.settlement import Settlement
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")

def seed_data(num_expenses: int = 10000):
    db: Session = SessionLocal()
    try:
        # Create a group
        group = Group(name="Performance Group", currency="USD")
        db.add(group)
        db.commit()
        
        # Create users
        users = []
        for i in range(10):
            user = User(email=f"perf_user_{uuid.uuid4()}@test.com", hashed_password=pwd_context.hash("pass"))
            db.add(user)
            users.append(user)
        db.commit()
        
        # Add members to group
        for u in users:
            member = GroupMember(group_id=group.id, user_id=u.id)
            db.add(member)
        db.commit()
        
        # Insert bulk expenses
        expenses = []
        splits = []
        
        print(f"Generating {num_expenses} expenses...")
        for i in range(num_expenses):
            payer = random.choice(users)
            expense = Expense(
                group_id=group.id,
                payer_id=payer.id,
                amount_minor=1000,
                description=f"Seed {i}",
                idempotency_key=str(uuid.uuid4())
            )
            db.add(expense)
            db.flush() # flush to get expense.id
            
            # Split equally among 5 random members
            participants = random.sample(users, 5)
            for p in participants:
                split = ExpenseSplit(
                    expense_id=expense.id,
                    user_id=p.id,
                    amount_minor=200
                )
                db.add(split)
                
            if i % 1000 == 0:
                db.commit()
                print(f"{i} inserted")
                
        db.commit()
        print("Done!")
    finally:
        db.close()

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10000
    seed_data(n)
