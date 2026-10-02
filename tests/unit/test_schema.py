from sqlalchemy.schema import CreateTable
from app.db import engine, Base
import app.models

def test_models_exist():
    # Will fail until models are imported and defined
    tables = Base.metadata.tables
    assert "users" in tables
    assert "groups" in tables
    assert "group_members" in tables
