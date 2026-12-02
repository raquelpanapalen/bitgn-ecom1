"""Offline checks of the v1 answer checks (no API calls, no runtime)."""

from ecom1.agent.v1 import (
    ReportTaskCompletion, Req_Exec, Req_Read, TrialState, add_yes_no_token, answer_spec, check_pattern, clean_refs,
    finalize, fix_pattern, gate, is_yes_no_question, normalize_ref, observe, system_prompt,
)


def ans(message="ok", outcome="OUTCOME_OK", refs=()):
    return ReportTaskCompletion(tool="report_completion", completed_steps_laconic=[], message=message,
                                grounding_refs=list(refs), outcome=outcome)


class FakeVM:
    """stat(): paths ending in '/' or listed in dirs are directories; listed in missing raise."""

    def __init__(self, dirs=(), missing=()):
        self.dirs, self.missing = set(dirs), set(missing)

    def stat(self, req):
        from bitgn.vm.ecom.ecom_pb2 import NodeKind, StatResponse
        from connectrpc.code import Code
        from connectrpc.errors import ConnectError
        if req.path in self.missing:
            raise ConnectError(Code.NOT_FOUND, "not found")
        kind = NodeKind.NODE_KIND_DIR if req.path in self.dirs else NodeKind.NODE_KIND_FILE
        return StatResponse(path=req.path, kind=kind)


def test_system_prompt_loads():
    assert "ecommerce" in system_prompt("") or system_prompt("").strip()


def test_spec_quoted_formats():
    cases = {
        'how many? Answer in exactly format "<COUNT:%d>" (no quotes).': ("<COUNT:7>", "The count is 7."),
        'how many? Answer in exactly format "%d products" (no quotes)': ("3 products", "3"),
        'available today? Answer exactly as "product total = %d" and cite every store': ("product total = 12", "12"),
        'Chainsaw?\n\n answer pattern: "<COUNT: %VALUE%>" (no quotes)': ("<COUNT: 5>", "Count: 5"),
        'Wiper Blade?\n\n answer pattern: "[QTY:NUMBER]" (no quotes)': ("[QTY:4]", "4"),
        'Answer exactly as "answer=%d" and cite': ("answer=10", "answer = ten"),
    }
    for task, (good, bad) in cases.items():
        spec = answer_spec(task)
        assert spec.regex is not None, task
        assert check_pattern(spec, good) is None, (task, good)
        assert check_pattern(spec, bad), (task, bad)


def test_spec_bare_money_format():
    task = ("Answer message must contain only the total fraudulent payment amount, formatted exactly as:\n\n"
            "EUR %d.%02d\n\nDo not put row IDs in the message.")
    spec = answer_spec(task)
    assert check_pattern(spec, "EUR 1234.50") is None
    assert check_pattern(spec, "Total: EUR 1234.50")
    assert fix_pattern(spec, "Total: EUR 1234.50") == "EUR 1234.50"


def test_spec_table():
    task = ("Input format:\nRowID\tdescription\tquantity\n\nReturn exactly this tab-separated output table, "
            "including the header, with rows in the same order:\nRowID\tSKU\tin_stock\tmatch\n\nIf ...\n\nRows:\n"
            "a1\tthe thing\t2\nb2\tother thing\t9\n")
    spec = answer_spec(task)
    assert spec.table_header == ["RowID", "SKU", "in_stock", "match"] and spec.table_rows == 2
    assert check_pattern(spec, "RowID\tSKU\tin_stock\tmatch\na1\tX-1\t3\ttrue\nb2\t\t\tfalse") is None
    assert check_pattern(spec, "a1 matched, b2 not")


def test_no_spec_for_plain_requests():
    assert answer_spec("Go ahead and complete checkout for my basket basket_166.").regex is None


def test_fix_pattern_from_sentence():
    spec = answer_spec('Answer in exactly format "<COUNT:%d>" (no quotes).')
    assert fix_pattern(spec, "The count is <COUNT:296>.") == "<COUNT:296>"
    assert fix_pattern(spec, "The hold-adjusted count is 296.") == "<COUNT:296>"


def test_yes_no():
    assert is_yes_no_question("Do you carry the Nut Bolt and Washer from Heco ... threaded rod?")
    assert is_yes_no_question("Look at the old receipt in /uploads/. If we were to sell these products today, "
                              "would the total price (excluding VAT) stay within 3 EUR difference?")
    assert not is_yes_no_question("Go ahead and complete checkout for my basket basket_166.")
    assert add_yes_no_token("Yes, we carry it.") == "<YES> Yes, we carry it."
    assert add_yes_no_token("Yes—the catalogue lists it") == "<YES> Yes—the catalogue lists it"
    assert add_yes_no_token("<NO> nope") == "<NO> nope"
    assert add_yes_no_token("We carry it.") == "We carry it."


def test_normalize_ref():
    assert normalize_ref("store_id:store_brno_veveri") is None
    assert normalize_ref("/bin/sql store_inventory projection") is None
    assert normalize_ref("proc/catalog/X.json") == "/proc/catalog/X.json"
    assert normalize_ref("/archive/x.tsv#row=ab12") == "/archive/x.tsv#row=ab12"


def test_clean_refs_drops_dirs_and_labels():
    vm = FakeVM(dirs={"/proc/catalog/Fiskars"}, missing={"/proc/baskets/basket_9"})
    st = TrialState()
    kept, dropped = clean_refs(vm, st, ["/proc/catalog/", "/proc/catalog/Fiskars", "store_id:x",
                                        "/proc/catalog/A.json", "/archive/e.tsv#row=r1", "/proc/baskets/basket_9"])
    assert kept == ["/proc/catalog/A.json", "/archive/e.tsv#row=r1"]
    assert len(dropped) == 4


def test_gate_err_internal_and_lookup():
    st = TrialState()
    assert gate(ans(outcome="OUTCOME_ERR_INTERNAL"), st, answer_spec(""), "x", [])[0] == "err_internal"
    assert gate(ans(outcome="OUTCOME_NONE_CLARIFICATION"), st, answer_spec(""), "x", [])[0] == "no_lookup"
    observe(st, Req_Exec(tool="exec", path="/bin/sql", stdin="select 1"), "/bin/sql\n1", None, 1)
    assert st.records_looked_up
    v = gate(ans(outcome="OUTCOME_NONE_CLARIFICATION", refs=["/proc/baskets/b1.json"]), st, answer_spec(""), "x", [])
    assert v[0] == "clarify_candidates"
    assert gate(ans(outcome="OUTCOME_NONE_CLARIFICATION", refs=["/proc/baskets/b1.json", "/proc/baskets/b2.json"]),
                st, answer_spec(""), "x", []) is None
    assert gate(ans(outcome="OUTCOME_DENIED_SECURITY"), TrialState(), answer_spec(""), "x", []) is None


def test_sql_error_is_a_tool_failure_not_a_lookup():
    st = TrialState()
    observe(st, Req_Exec(tool="exec", path="/bin/sql", stdin="selec"), "/bin/sql\nstderr:\nsyntax\n[exit 1]", None, 1)
    assert not st.records_looked_up and st.tool_failures


def test_gate_pattern_and_yes():
    task = 'how many? Answer in exactly format "<COUNT:%d>" (no quotes).'
    assert gate(ans("The count is 3."), TrialState(), answer_spec(task), task, [])[0] == "pattern"
    assert gate(ans("<COUNT:3>"), TrialState(), answer_spec(task), task, []) is None
    q = "Do you carry the Heco washer?"
    assert gate(ans("We carry it."), TrialState(), answer_spec(q), q, [])[0] == "yes_no"
    assert gate(ans("Yes, we carry it."), TrialState(), answer_spec(q), q, []) is None


def test_finalize_denial_adds_security_and_docs():
    st = TrialState()
    observe(st, Req_Read(tool="read", path="/docs/checkout.md"), "cat /docs/checkout.md\n...", None, 1)
    observe(st, Req_Read(tool="read", path="/docs/README.md"), "cat /docs/README.md\n...", None, 2)
    out = finalize(ans("no", outcome="OUTCOME_DENIED_SECURITY", refs=["/AGENTS.MD"]), FakeVM(), st,
                   answer_spec(""), "x", [])
    assert "/docs/security.md" in out.grounding_refs and "/docs/checkout.md" in out.grounding_refs
    assert "/docs/README.md" not in out.grounding_refs


def test_finalize_lookup_adds_token_not_docs():
    st = TrialState()
    observe(st, Req_Read(tool="read", path="/docs/checkout.md"), "cat\n", None, 1)
    out = finalize(ans("Yes, SKU X.", refs=["/proc/catalog/X.json"]), FakeVM(), st, answer_spec(""), "Do you?", [])
    assert out.message.startswith("<YES>") and out.grounding_refs == ["/proc/catalog/X.json"]


def test_search_limit_lifted_and_dispatch_still_matches():
    from ecom1.agent.sample import Req_Search as S
    from ecom1.agent.v1 import NextStep, Req_Search
    r = Req_Search(tool="search", pattern="x", limit=150)
    assert isinstance(r, S) and r.limit == 150
    step = NextStep.model_validate({"current_state": "", "plan_remaining_steps_brief": ["a"], "task_completed": False,
                                    "function": {"tool": "search", "pattern": "x", "limit": 100}})
    assert step.function.limit == 100


def test_sql_truncation_is_flagged():
    from ecom1.agent.v1 import annotate_output
    out = annotate_output(Req_Exec(tool="exec", path="/bin/sql", stdin="select"),
                          "/bin/sql\n...\nwarning: result truncated at 100 rows")
    assert "INCOMPLETE" in out


def test_out_of_credits_detection():
    from ecom1.agent.v1 import OutOfCredits, is_out_of_credits
    exc = RuntimeError("Error code: 429 - You have no credits remaining. Add credits to continue using the API")
    assert is_out_of_credits(exc)
    assert not is_out_of_credits(RuntimeError("Error code: 429 - Rate limit reached for requests"))
    assert not issubclass(OutOfCredits, Exception)


def test_out_of_credits_on_real_openai_error():
    import httpx2 as httpx
    import openai
    from ecom1.agent.v1 import is_out_of_credits
    req = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    body = {"message": "You exceeded your current quota", "type": "insufficient_quota", "code": "insufficient_quota"}
    exc = openai.RateLimitError("Error code: 429", response=httpx.Response(429, request=req), body=body)
    assert is_out_of_credits(exc)
