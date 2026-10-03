import pytest
from app.db.database import engine
from app.db.base import Base
import app.db.models


@pytest.fixture(autouse=True)
def setup_database():
    Base.metadata.create_all(bind=engine)
    yield
