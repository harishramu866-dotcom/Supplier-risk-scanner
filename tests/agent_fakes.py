"""A scripted fake model and a fake search, for testing the researcher agent without live APIs."""

from types import SimpleNamespace

from risk_scanner.scoring import CATEGORY_NAMES


def text(content):
    return SimpleNamespace(type="text", text=content)


def use(block_id, name, **tool_input):
    return SimpleNamespace(type="tool_use", id=block_id, name=name, input=tool_input)


def reply(*blocks, stop="tool_use"):
    return SimpleNamespace(content=list(blocks), stop_reason=stop)


class ScriptedModel:
    """Plays back the scripted replies in order and records what it was sent each time."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        if not self.replies:
            raise AssertionError("the agent called the model more times than the test scripted")
        return self.replies.pop(0)


class FakeSearch:
    """Returns one result per query, at /news/1, /news/2, ... in the order the searches ran."""

    def __init__(self):
        self.queries = []

    def __call__(self, query):
        self.queries.append(query)
        n = len(self.queries)
        return [{"title": f"Result {n}", "snippet": f"About {query}", "url": f"https://example.com/news/{n}"}]


def findings(identity=("Confirmed", "The domain acme.com matches."), labor_source="https://example.com/news/1"):
    categories = {name: {"status": "Unknown", "findings": []} for name in CATEGORY_NAMES}
    categories["labor"] = {
        "status": "Flagged",
        "findings": [{"claim": "Workers went on strike.", "source": labor_source, "confidence": "High"}],
    }
    return {"categories": categories, "identity_check": {"status": identity[0], "note": identity[1]}}


def all_unknown():
    return {
        "categories": {name: {"status": "Unknown", "findings": []} for name in CATEGORY_NAMES},
        "identity_check": {"status": "Unverified", "note": "Nothing concrete matched."},
    }
