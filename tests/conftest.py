"""pytest fixtures shared across tests."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest
import pytest_asyncio

from sct.app import boot


@pytest_asyncio.fixture
async def app():
    tmp = Path(tempfile.mkdtemp(prefix="sct-test-"))
    try:
        a = await boot(data_dir=tmp)
        try:
            yield a
        finally:
            await a.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture
def tmp_db(tmp_path: Path) -> Path:
    return tmp_path / "events.db"
