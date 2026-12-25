import os

import pytest

from xisobot.config import Settings
from xisobot.db import Base, Database
from xisobot.extract import RuleExtractor
from xisobot.service import Service
from xisobot.stt import Transcript, Word

TOKEN = "123456:TEST"


def transcript(text, language="uz", confidence=0.95, low=()):
    """A provider result in which the words listed in `low` were heard poorly."""
    words = [Word(w, 0.2 if w.strip(".,") in low else confidence) for w in text.split()]
    return Transcript(text, language, words)


class FakeStt:
    name = "fake"
    formats = frozenset({"ogg"})

    def __init__(self):
        self.results = []
        self.calls = []

    async def transcribe(self, audio, filename, force_uzbek=False):
        self.calls.append((audio, filename, force_uzbek))
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class FakeExtractor:
    """Returns prepared proposals, to imitate a model that makes mistakes."""

    def __init__(self, result):
        self.result = result

    async def extract(self, text, today):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.fixture
def settings():
    return Settings(_env_file=None, bot_token=TOKEN, allowed_user_ids=[])


@pytest.fixture
async def db(tmp_path):
    """SQLite by default. Set TEST_DATABASE_URL to an empty PostgreSQL database to test there."""
    database = Database(os.environ.get("TEST_DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db"))
    await database.create_tables()
    yield database
    async with database.engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await database.close()


@pytest.fixture
def stt():
    return FakeStt()


@pytest.fixture
def service(db, settings, stt):
    return Service(db, settings, RuleExtractor(), stt)
