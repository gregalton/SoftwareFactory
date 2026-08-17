from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


@pytest.fixture()
def factory_root(tmp_path: Path) -> Path:
    """A throwaway factory root with the real factory.yaml and prompts."""
    shutil.copy(ROOT / "factory.yaml", tmp_path / "factory.yaml")
    shutil.copytree(ROOT / "prompts", tmp_path / "prompts")
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    return tmp_path
