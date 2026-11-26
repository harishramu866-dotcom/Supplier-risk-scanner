import os


def test_the_real_api_keys_never_reach_the_tests():
    # Importing these runs load_dotenv(), which must not replace the dummy keys conftest.py set.
    # With dummy keys, a call that slips past a fake fails with an authentication error, not a bill.
    from risk_scanner import pipeline, research_agent, search_agent  # noqa: F401

    assert os.environ["ANTHROPIC_API_KEY"] == "sk-ant-test-not-a-real-key"
    assert os.environ["BRAVE_API_KEY"] == "test-not-a-real-key"
