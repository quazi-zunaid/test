import json

from app.config import ROOT


def fixture(name: str):
    return json.loads(
        (ROOT / "contracts" / "fixtures" / f"{name}.json").read_text(encoding="utf8")
    )
