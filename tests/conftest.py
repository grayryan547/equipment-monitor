import os

os.environ["API_KEY"] = "test-key"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite:///./test.db")

import pytest
from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app


@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(app, headers={"X-API-Key": "test-key"}) as test_client:
        yield test_client


@pytest.fixture
def machine(client):
    body = {"name": "Chiller 1", "kind": "chiller", "location": "Roof"}
    return client.post("/api/equipment", json=body).json()["id"]
