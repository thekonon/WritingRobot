import os
import tempfile
from pathlib import Path

# GUI tests run headless; must be set before Qt creates the application
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from src import logger  # noqa: E402

# Tests provoke errors on purpose; keep them out of the real logs/log.log
logger.LOG_DIR = Path(tempfile.mkdtemp(prefix="controlapp-test-logs-"))


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app
