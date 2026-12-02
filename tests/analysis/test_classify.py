"""The classifier reads both trace shapes: sample-style step events and main-agent (Pydantic AI) messages."""

import json

from ecom1.analysis.classify import classify, load_trials, message_lookups


def _call(i, tool, args):
    return {"part_kind": "tool-call", "tool_name": tool, "args": json.dumps(args), "tool_call_id": f"c{i}"}


def _ret(i, tool, content):
    return {"part_kind": "tool-return", "tool_name": tool, "content": content, "tool_call_id": f"c{i}"}


MESSAGES = [
    {"kind": "response", "parts": [_call(1, "read", {"path": "/docs/checkout.md"}),
                                   _call(2, "read", {"path": "/proc/baskets/basket_1.json"}),
                                   _call(3, "sql", {"query": "select 1"}),
                                   _call(4, "sql", {"query": "selec"}),
                                   _call(5, "find_products", {"text": "the X from Y in the Z line"})]},
    {"kind": "request", "parts": [_ret(1, "read", "cat"), _ret(2, "read", "{}"), _ret(3, "sql", "1"),
                                  _ret(4, "sql", "stderr:\nsyntax\n[exit 1]"), _ret(5, "find_products", "MATCH")]},
]


def test_message_lookups():
    assert message_lookups(MESSAGES) == (1, 3)  # doc read; record read + good SQL + find_products, not failed SQL


def test_main_agent_trial_uses_sent_refs_and_checks(tmp_path):
    (tmp_path / "trials").mkdir()
    events = [
        {"kind": "trial_start", "instruction": "check out my basket"},
        {"kind": "messages", "messages": MESSAGES},
        {"kind": "trial_end", "end_reason": "answered", "answer": {"message": "raw", "grounding_refs": ["/x/"]},
         "message": "sent", "refs": ["/docs/security.md"], "lookups": 4,
         "checks": [{"check": "bad_refs"}, {"verdict": "checkout"}]},
    ]
    (tmp_path / "trials" / "t21.jsonl").write_text("\n".join(json.dumps(e) for e in events))
    summary = {"run_id": "run-abcdefgh", "trials": {"t21": {
        "score": 0.0, "score_detail": ["expected outcome OUTCOME_OK, got OUTCOME_DENIED_SECURITY"],
        "end_reason": "answered", "outcome": "OUTCOME_DENIED_SECURITY", "steps": 3}}}
    [t] = load_trials(tmp_path, summary)
    assert (t.message, t.refs, t.lookups, t.bounces, t.doc_reads) == ("sent", ["/docs/security.md"], 4, ["bad_refs"], 1)
    assert classify(t) == "over-refusal: DENIED_SECURITY (expected OK)"


def test_prod_runs_need_prod_ok(tmp_path, capsys):
    import pytest
    from ecom1.analysis.classify import main
    run = tmp_path / "run-x__prod"
    (run / "trials").mkdir(parents=True)
    summary = {"run_id": "run-prodtest1", "benchmark_id": "bitgn/ecom1-prod", "trials": {"t01": {
        "score": 0.0, "score_detail": ["answer missing required reference '/docs/security.md'"],
        "end_reason": "answered", "outcome": "OUTCOME_DENIED_SECURITY", "steps": 2}}}
    (run / "summary.json").write_text(json.dumps(summary))
    (run / "trials" / "t01.jsonl").write_text(json.dumps(
        {"kind": "messages", "messages": MESSAGES}) + "\n" + json.dumps(
        {"kind": "trial_end", "end_reason": "answered", "answer": {}, "message": "no", "refs": ["/docs/x.md"]}))
    with pytest.raises(SystemExit):
        main([str(run)])
    main([str(run), "--prod-ok"])
    assert "ref missing: /docs/security.md" in capsys.readouterr().out
    main([str(run), "--trial", "t01", "--prod-ok"])
    out = capsys.readouterr().out
    assert "[call] find_products" in out and "SENT:" in out
