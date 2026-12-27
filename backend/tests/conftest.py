import os

import pytest

from app.config import Settings

# Some terminals load the root .env into the environment. A test must never pick up a real key,
# bucket or database from there: it would call outside services, and behave differently.
for name in Settings.model_fields:
    if name != "firebase_auth_emulator_host":  # set on purpose for the end-to-end tests
        os.environ.pop(name.upper(), None)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
