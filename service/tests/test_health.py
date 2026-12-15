import json

from app.config import ROOT
from app.fixtures import fixture
from app.main import app


def test_health(client):
    assert client.get("/health").json() == fixture("health")
    assert client.get("/docs").status_code == 200


def test_openapi():
    assert app.openapi() == json.loads((ROOT / "contracts/openapi.json").read_text())
    assert sum(len(methods) for methods in app.openapi()["paths"].values()) == 41
