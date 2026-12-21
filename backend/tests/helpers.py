import os
import tempfile
import unittest
from unittest import mock

from backend import db


def use_temp_db(test: unittest.TestCase) -> None:
    """Point the shared SQLite file at a temporary directory for one test."""
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    patcher = mock.patch.dict(os.environ, {db.DB_PATH_ENV_VAR: os.path.join(tmp.name, "jobs.db")})
    patcher.start()
    test.addCleanup(patcher.stop)
