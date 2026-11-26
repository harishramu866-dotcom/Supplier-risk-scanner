import json
import os
from types import SimpleNamespace

import pytest

# Tests must never spend money. This runs before any module calls load_dotenv(), which does not
# override variables that are already set, so the real keys in .env never reach a test: a call
# that slips past a fake fails with an authentication error instead of being billed.
os.environ["ANTHROPIC_API_KEY"] = "sk-ant-test-not-a-real-key"
os.environ["BRAVE_API_KEY"] = "test-not-a-real-key"


class FakeClient:
    """Stands in for anthropic.Anthropic so tests never touch the live API."""

    def __init__(self, response):
        self.text = response if isinstance(response, str) else json.dumps(response)
        self.prompts = []
        self.messages = self

    def create(self, **kwargs):
        self.prompts.append(kwargs["messages"][0]["content"])
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.text)])


@pytest.fixture
def fake_client():
    return FakeClient
