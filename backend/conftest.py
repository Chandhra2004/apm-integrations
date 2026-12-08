"""Keep automated tests off the development SQLite database and model."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest


def pytest_configure(config):
    storage = TemporaryDirectory(prefix="apm-pytest-")
    environment = pytest.MonkeyPatch()
    environment.setenv("APM_DATABASE_PATH", str(Path(storage.name) / "test.db"))
    environment.setenv("NVIDIA_API_KEY", "")
    environment.setenv("HF_HUB_OFFLINE", "1")
    environment.setenv("ENABLE_LIVE_RESEARCH", "false")

    def cleanup():
        database = sys.modules.get("app.database")
        if database is not None:
            database.engine.dispose()
        environment.undo()
        storage.cleanup()

    config.add_cleanup(cleanup)
