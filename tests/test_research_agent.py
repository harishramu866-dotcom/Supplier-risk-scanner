"""The researcher agent, driven by a scripted fake model and a fake search. No live APIs."""

import json
from pathlib import Path

import pytest

from risk_scanner.research_agent import (
    MAX_MODEL_TURNS,
    MAX_SEARCHES,
    MODEL,
    SYSTEM_PROMPT,
    agent_scan,
    build_tools,
)
from risk_scanner.scoring import CATEGORY_NAMES
from risk_scanner.validation import validate_category_result
from agent_fakes import FakeSearch, ScriptedModel, all_unknown, findings, reply, text, use

CONTEXT = {"country": "Taiwan", "website_domain": "acme.com"}


@pytest.fixture(autouse=True)
def in_temp_folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)


def run(model, search=None, context=CONTEXT, **kwargs):
    lines = []
    result = agent_scan(
        "Acme Corp", context, log=lines.append, client=model, search_fn=search or FakeSearch(), **kwargs
    )
    return result, lines


def test_searches_in_one_turn_run_together_and_come_back_in_one_message():
    search = FakeSearch()
    model = ScriptedModel(
        reply(text("Checking labor first."), use("a", "search_web", query="acme strike"), use("b", "search_web", query="acme wages")),
        reply(use("c", "submit_findings", **findings())),
    )

    result, lines = run(model, search)

    assert search.queries == ["acme strike", "acme wages"]
    results = model.calls[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["a", "b"]
    assert all(r["type"] == "tool_result" and "is_error" not in r for r in results)
    assert json.loads(results[0]["content"])[0]["url"] == "https://example.com/news/1"
    assert len(model.calls) == 2
    assert result["categories"]["labor"]["status"] == "Flagged"
    assert result["identity_check"] == {"status": "Confirmed", "note": "The domain acme.com matches."}
    assert result["supplier_context"] == CONTEXT
    assert result["completeness_addendum"] is None
    assert (result["model_turns"], len(result["searches"])) == (2, 2)
    assert "[turn 1] Checking labor first." in lines
    assert "[search 1/20] acme strike -> 1 results" in lines
    assert "[search 2/20] acme wages -> 1 results" in lines


def test_the_model_sees_the_prompt_the_tools_and_the_context_and_is_not_forced_to_call_a_tool():
    model = ScriptedModel(reply(use("a", "search_web", query="q")), reply(use("b", "submit_findings", **findings())))
    run(model)

    first = model.calls[0]
    assert first["model"] == MODEL
    assert first["system"] == SYSTEM_PROMPT
    assert [t["name"] for t in first["tools"]] == ["search_web", "submit_findings"]
    assert "tool_choice" not in first
    user_message = first["messages"][0]["content"]
    assert "Supplier: Acme Corp" in user_message and "- Country: Taiwan" in user_message
    assert "- Website domain: acme.com" in user_message


def test_rejected_findings_go_back_to_the_model_which_can_fix_them():
    broken = findings()
    del broken["categories"]["legal"]
    model = ScriptedModel(
        reply(use("a", "search_web", query="q")),
        reply(use("b", "submit_findings", **broken)),
        reply(use("c", "submit_findings", **findings())),
    )

    result, lines = run(model)

    rejection = model.calls[2]["messages"][-1]["content"][0]
    assert rejection["tool_use_id"] == "b" and rejection["is_error"] is True
    assert "rejected" in rejection["content"] and "legal" in rejection["content"]
    assert result["categories"]["labor"]["status"] == "Flagged"
    assert any("findings rejected" in line for line in lines)


def test_a_finding_must_cite_a_url_that_a_search_returned():
    model = ScriptedModel(
        reply(use("a", "search_web", query="q")),
        reply(use("b", "submit_findings", **findings(labor_source="https://invented.example/story"))),
        reply(use("c", "submit_findings", **findings())),
    )
    run(model)
    rejection = model.calls[2]["messages"][-1]["content"][0]
    assert rejection["is_error"] is True and "was not returned by any search" in rejection["content"]


def test_url_matching_ignores_a_trailing_slash_and_a_fragment():
    model = ScriptedModel(
        reply(use("a", "search_web", query="q")),
        reply(use("b", "submit_findings", **findings(labor_source="https://EXAMPLE.com/news/1/#section"))),
    )
    result, _ = run(model)
    assert result["categories"]["labor"]["status"] == "Flagged"


def test_flagged_needs_findings_and_other_statuses_must_not_list_any():
    flagged_empty = all_unknown()
    flagged_empty["categories"]["labor"]["status"] = "Flagged"
    unknown_with_finding = findings()
    unknown_with_finding["categories"]["legal"] = {
        "status": "Unknown",
        "findings": [{"claim": "x", "source": "https://example.com/news/1", "confidence": "Low"}],
    }
    model = ScriptedModel(
        reply(use("a", "search_web", query="q")),
        reply(use("b", "submit_findings", **flagged_empty)),
        reply(use("c", "submit_findings", **unknown_with_finding)),
        reply(use("d", "submit_findings", **findings())),
    )
    run(model)
    assert "Flagged but no findings" in model.calls[2]["messages"][-1]["content"][0]["content"]
    assert "Only Flagged categories list findings" in model.calls[3]["messages"][-1]["content"][0]["content"]


def test_the_search_cap_refuses_extra_searches_and_the_model_can_still_submit():
    search = FakeSearch()
    model = ScriptedModel(
        reply(use("a", "search_web", query="one"), use("b", "search_web", query="two"), use("c", "search_web", query="three")),
        reply(use("d", "submit_findings", **findings())),
    )

    result, lines = run(model, search, max_searches=2)

    assert search.queries == ["one", "two"]
    refused = model.calls[1]["messages"][-1]["content"][2]
    assert refused["tool_use_id"] == "c" and refused["is_error"] is True
    assert "Search limit reached (2 searches)" in refused["content"]
    assert len(result["searches"]) == 2
    assert "limit of 2 searches" in result["completeness_addendum"]
    assert "less thoroughly researched" in result["completeness_addendum"]
    assert any(line.startswith("[limit] search limit of 2 reached") for line in lines)


def test_the_default_caps_are_twenty_searches_and_a_fixed_number_of_turns():
    assert MAX_SEARCHES == 20
    assert 0 < MAX_MODEL_TURNS <= 50


def test_with_no_submission_after_the_caps_every_category_is_unknown_and_the_note_says_so():
    search = FakeSearch()
    model = ScriptedModel(
        reply(use("a", "search_web", query="one"), use("b", "search_web", query="two")),
        reply(use("c", "search_web", query="three")),
        reply(use("d", "search_web", query="four")),
        reply(use("e", "search_web", query="five")),
    )

    result, lines = run(model, search, max_searches=2, max_turns=4)

    assert len(model.calls) == 4
    assert search.queries == ["one", "two"]
    assert all(c == {"status": "Unknown", "findings": []} for c in result["categories"].values())
    assert list(result["categories"]) == list(CATEGORY_NAMES)
    assert result["identity_check"]["status"] == "Unverified"
    assert "limit of 2 searches" in result["completeness_addendum"]
    assert "limit of 4 model turns" in result["completeness_addendum"]
    assert "every category is marked Unknown" in result["completeness_addendum"]
    for category in result["categories"].values():
        validate_category_result(category)


def test_the_turn_cap_stops_a_model_that_never_submits():
    model = ScriptedModel(*[reply(text("Still thinking."), stop="end_turn") for _ in range(3)])

    result, _ = run(model, max_turns=3)

    assert len(model.calls) == 3
    assert "limit of 3 model turns" in result["completeness_addendum"]
    assert all(c["status"] == "Unknown" for c in result["categories"].values())


def test_a_model_that_stops_without_submitting_is_asked_to_submit():
    model = ScriptedModel(
        reply(text("I think I'm done."), stop="end_turn"),
        reply(use("a", "submit_findings", **all_unknown())),
    )
    result, _ = run(model)
    assert "submit_findings" in model.calls[1]["messages"][-1]["content"]
    assert result["completeness_addendum"] is None


def test_submitting_ends_the_scan_even_if_searches_were_requested_in_the_same_turn():
    search = FakeSearch()
    model = ScriptedModel(
        reply(use("a", "search_web", query="late"), use("b", "submit_findings", **all_unknown())),
    )
    result, _ = run(model, search)
    assert len(model.calls) == 1 and search.queries == []
    assert result["model_turns"] == 1


def test_ambiguous_identity_sets_every_category_to_unknown_with_no_findings():
    model = ScriptedModel(
        reply(use("a", "search_web", query="q")),
        reply(use("b", "submit_findings", **findings(identity=("Ambiguous", "Two companies share this name.")))),
    )
    result, lines = run(model)
    assert result["identity_check"] == {"status": "Ambiguous", "note": "Two companies share this name."}
    assert all(c == {"status": "Unknown", "findings": []} for c in result["categories"].values())
    assert any("Identity is Ambiguous" in line for line in lines)


def test_without_context_the_identity_is_always_unverified():
    model = ScriptedModel(
        reply(use("a", "search_web", query="q")),
        reply(use("b", "submit_findings", **findings(identity=("Confirmed", "Looks right.")))),
    )
    result, _ = run(model, context=None)
    assert result["identity_check"]["status"] == "Unverified"
    assert "supplier_context" not in result
    assert "Context: none supplied." in model.calls[0]["messages"][0]["content"]


def test_blank_queries_and_unknown_tools_get_errors_and_do_not_count_toward_the_cap():
    search = FakeSearch()
    model = ScriptedModel(
        reply(use("a", "search_web", query="   "), use("b", "frobnicate", x=1), use("c", "search_web", query="real")),
        reply(use("d", "submit_findings", **findings())),
    )
    result, _ = run(model, search, max_searches=1)
    results = model.calls[1]["messages"][-1]["content"]
    assert results[0]["is_error"] and "non-empty" in results[0]["content"]
    assert results[1]["is_error"] and "Unknown tool: frobnicate" in results[1]["content"]
    assert "is_error" not in results[2]
    assert search.queries == ["real"]
    assert result["completeness_addendum"] is None


def test_a_reply_cut_off_by_max_tokens_is_not_executed():
    search = FakeSearch()
    model = ScriptedModel(
        reply(use("a", "search_web", query="half-written"), stop="max_tokens"),
        reply(use("b", "search_web", query="real")),
        reply(use("c", "submit_findings", **findings())),
    )
    run(model, search)
    cut_off = model.calls[1]["messages"][-1]["content"][0]
    assert cut_off["is_error"] and "cut off" in cut_off["content"]
    assert search.queries == ["real"]


def test_a_refusal_stops_the_scan_with_an_error():
    model = ScriptedModel(reply(text("I can't help with that."), stop="refusal"))
    with pytest.raises(ValueError, match="declined"):
        run(model)


def test_the_trace_has_the_reasoning_each_query_and_a_result_count():
    model = ScriptedModel(
        reply(text("Looking at sanctions."), use("a", "search_web", query="acme OFAC")),
        reply(use("b", "submit_findings", **findings())),
    )
    _, lines = run(model)
    assert lines[0].startswith("=== Researching Acme Corp")
    assert "Limits: 20 searches, 30 model turns" in lines
    assert "[turn 1] Looking at sanctions." in lines
    assert "[search 1/20] acme OFAC -> 1 results" in lines
    assert "[result] labor: Flagged (1 findings)" in lines
    assert any(line.startswith("Done: 1 searches over 2 model turns") for line in lines)


def test_an_empty_search_is_reported_as_no_results():
    model = ScriptedModel(reply(use("a", "search_web", query="obscure")), reply(use("b", "submit_findings", **all_unknown())))
    run(model, lambda query: [])
    assert model.calls[1]["messages"][-1]["content"][0]["content"] == "No results."


def test_the_extraction_file_and_the_search_record_are_saved(tmp_path):
    model = ScriptedModel(reply(use("a", "search_web", query="q")), reply(use("b", "submit_findings", **findings())))
    run(model)

    extraction = json.loads(next((tmp_path / "output").glob("*_extraction_*.json")).read_text(encoding="utf-8"))
    assert extraction["supplier_context"] == CONTEXT
    assert extraction["identity_check"]["status"] == "Confirmed"
    assert extraction["categories"]["labor"]["status"] == "Flagged"

    record = json.loads(next((tmp_path / "output" / "agent_runs").glob("*.json")).read_text(encoding="utf-8"))
    assert record["searches"][0]["query"] == "q" and record["findings_submitted"] is True


def test_the_submit_findings_tool_takes_the_findings_part_of_the_report_schema():
    schema = {tool["name"]: tool["input_schema"] for tool in build_tools()}["submit_findings"]
    assert schema["required"] == ["categories", "identity_check"]
    assert list(schema["properties"]["categories"]["properties"]) == list(CATEGORY_NAMES)
    assert schema["properties"]["identity_check"]["properties"]["status"]["enum"] == ["Confirmed", "Ambiguous", "Unverified"]
    assert "$ref" not in json.dumps(schema)


@pytest.mark.parametrize(
    "rule",
    [
        "Never default to Clear because nothing was found; use Unknown.",
        "Verify results are about this exact company, using the supplied context (country, domain, industry, parent company).",
        "Every finding needs a source URL and a confidence level.",
        "Do not invent findings.",
        "Ambiguous identity means no attribution, and affected categories are Unknown.",
        "Do not mark a category Clear without at least two relevant searches on it.",
        'DO NOT default to "Clear" just because you found nothing. Absence of evidence is not evidence of absence.',
    ],
)
def test_the_required_rules_are_in_the_system_prompt_word_for_word(rule):
    assert rule in SYSTEM_PROMPT


def test_the_prompt_document_contains_the_exact_system_prompt():
    document = (Path(__file__).resolve().parent.parent / "research_agent.md").read_text(encoding="utf-8")
    assert SYSTEM_PROMPT in document
