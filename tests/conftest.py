import dataclasses
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import os  # noqa: E402

# Unit tests never call a real model or speech service: pin the providers so a local .env cannot change them.
os.environ["AGENT_PROVIDER"] = "anthropic"
os.environ["SPEECH_PROVIDER"] = "browser"

from app.config import load_settings  # noqa: E402
from app.services import build_services  # noqa: E402


@pytest.fixture()
def services(tmp_path):
    settings = dataclasses.replace(load_settings(), db_path=tmp_path / "ops.sqlite3", outputs_dir=tmp_path / "out")
    return build_services(settings)
