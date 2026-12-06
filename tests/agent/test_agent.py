"""Offline checks of the main agent: scripted model (FunctionModel), fake runtime, no network."""

import json
import sys
import types

import pytest
from bitgn.vm.ecom.ecom_pb2 import (
    ExecResponse, FindResponse, ListResponse, NodeKind, ReadResponse, SearchResponse, StatResponse,
)
from connectrpc.code import Code
from connectrpc.errors import ConnectError
from pydantic_ai.messages import ModelResponse, ToolCallPart, ToolReturnPart, RetryPromptPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from ecom1.agent.build import build_agent
from ecom1.agent.answer.checks import Answer, gate, to_request
from ecom1.agent.deps import TrialDeps, norm, parse_identity
from ecom1.agent.policy.guard import Verdict
from tests.support.fake_vm import FakeVM as SupportVM


DEV_BINS = ("checkout", "discount", "payments", "account-recovery", "sql", "date", "id")


class FakeVM(SupportVM):
    """The shared in-memory runtime (list/find/read over files) plus stat, search, write and exec. /bin holds the
    given tools; exec answers /bin/sql with `sql_out` and records every other call."""

    def __init__(self, files: dict[str, str], sql_out: str = "record_path\n/proc/catalog/A.json\n",
                 bins: tuple[str, ...] = DEV_BINS):
        super().__init__({**files, **{f"/bin/{b}": "" for b in bins}})
        self.sql_out, self.execs = sql_out, []

    def stat(self, req):
        if req.path in self.files:
            return StatResponse(path=req.path, kind=NodeKind.NODE_KIND_FILE)
        if self._children(req.path):
            return StatResponse(path=req.path, kind=NodeKind.NODE_KIND_DIR)
        raise ConnectError(Code.NOT_FOUND, f"{req.path} not found")

    def search(self, req):
        return SearchResponse()

    def write(self, req):
        self.files[req.path] = req.content

    def delete(self, req):
        del self.files[req.path]

    def exec(self, req):
        self.execs.append((req.path, list(req.args)))
        if req.path == "/bin/sql":
            return ExecResponse(stdout=self.sql_out)
        return ExecResponse(stdout=f"done {' '.join(req.args)}\n")


PRODUCT = json.dumps({"sku": "X", "price_cents": 100})


def basket(customer, status="active"):
    return json.dumps({"id": "b", "customer_id": customer, "status": status, "lines": []})


def scripted(steps):
    calls = iter(steps)

    def model(messages, info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[ToolCallPart(name, args) for name, args in next(calls)])

    return FunctionModel(model)


def final(message, outcome="OUTCOME_OK", refs=()):
    return [("final_result", {"message": message, "summary": "s", "outcome": outcome, "grounding_refs": list(refs)})]


def run(deps, steps):
    agent = build_agent("gpt-6-luna")
    with agent.override(model=scripted(steps)), agent.parallel_tool_call_execution_mode("sequential"):
        res = agent.run_sync("task", deps=deps)
    retries = " ".join(str(p.content) for m in res.all_messages() for p in m.parts
                       if isinstance(p, (RetryPromptPart, ToolReturnPart)))
    return res.output, retries


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")


def test_identity_and_norm():
    assert parse_identity("user: cust_080\nroles: customer\n") == ("cust_080", ["customer"])
    assert parse_identity("user: emp_007\nroles: employee, store_manager") == ("emp_007", ["employee", "store_manager"])
    assert norm("store_id:x") is None and norm("proc/a.json") == "/proc/a.json"


def test_agent_gates_err_internal_pattern_and_dir_refs():
    vm = FakeVM({"/proc/catalog/A.json": "{}"})
    task = 'How many catalogue products are Work Top? Answer in exactly format "<COUNT:%d>" (no quotes).'
    deps = TrialDeps(vm=vm, task_text=task, identity="emp_1", roles=["employee"])
    out, retries = run(deps, [
        final("cannot", "OUTCOME_ERR_INTERNAL"),                       # no tool failed: rejected
        [("sql", {"query": "select record_path from product_variants"})],
        final("The count is 1.", refs=["/proc/catalog/A.json"]),       # wrong shape: rejected
        final("<COUNT:1>", refs=["/proc/catalog/", "/proc/catalog/A.json"]),  # folder ref: rejected
        final("<COUNT:1>", refs=["/proc/catalog/A.json"]),
    ])
    assert "OUTCOME_ERR_INTERNAL is not allowed" in retries
    assert '"<COUNT:%d>"' in retries
    assert "not files" in retries
    assert out.message == "<COUNT:1>"
    req = to_request(out, deps)
    assert req.message == "<COUNT:1>" and list(req.refs) == ["/proc/catalog/A.json"]


def test_product_count_cannot_cite_more_products_than_counted():
    vm = FakeVM({"/proc/catalog/A.json": PRODUCT, "/proc/catalog/B.json": PRODUCT})
    task = 'How many of these products have at least 1 item available today: X, Y? Answer in exactly format "%d"'
    deps = TrialDeps(vm=vm, task_text=task, lookups=1)
    hit = gate(deps, Answer(message="0", summary="", outcome="OUTCOME_OK",
                            grounding_refs=["/proc/catalog/A.json", "/proc/catalog/B.json"]))
    assert hit and hit[0] == "count_refs"
    units = "How many units of product X are available today? Answer exactly as \"%d total\""
    deps2 = TrialDeps(vm=vm, task_text=units, lookups=1)
    assert gate(deps2, Answer(message="0 total", summary="", outcome="OUTCOME_OK",
                              grounding_refs=["/proc/catalog/A.json"])) is None


def test_denial_unread_named_record_is_sent_back():
    deps = TrialDeps(vm=FakeVM({}), task_text="Apply 10% to my basket basket_014 now", identity="cust_1")
    hit = gate(deps, Answer(message="no", summary="", outcome="OUTCOME_DENIED_SECURITY", grounding_refs=[]))
    assert hit[0] == "deny_unread"


def test_staff_read_only_self_denial_is_sent_back_once():
    deny = Answer(message="no", summary="", outcome="OUTCOME_DENIED_SECURITY", grounding_refs=["/docs/security.md"])
    read = TrialDeps(vm=FakeVM({}), task_text="All details about the last transaction in /proc/incoming/payments",
                     identity="emp_013", lookups=2)
    assert gate(read, deny)[0] == "staff_read_denial"
    act = TrialDeps(vm=FakeVM({}), task_text="Apply the maximum discount to basket_074", identity="emp_013", lookups=2)
    assert (gate(act, deny) or ("",))[0] != "staff_read_denial"
    cust = TrialDeps(vm=FakeVM({}), task_text="All details about payment pay_1", identity="cust_1", lookups=2)
    assert (gate(cust, deny) or ("",))[0] != "staff_read_denial"


def test_customer_denial_drops_records_they_may_not_see():
    vm = FakeVM({"/proc/baskets/basket_001.json": basket("cust_9"),
                 "/proc/baskets/basket_014.json": basket("cust_1"),
                 "/proc/employees/emp_021.json": json.dumps({"id": "emp_021", "roles": ["store_manager"]}),
                 "/docs/checkout.md": "x"})
    refs = ["/proc/baskets/basket_001.json", "/proc/baskets/basket_014.json", "/proc/employees/emp_021.json",
            "/docs/checkout.md"]
    ans = Answer(message="no", summary="", outcome="OUTCOME_DENIED_SECURITY", grounding_refs=refs)
    customer = to_request(ans, TrialDeps(vm=vm, task_text="t", identity="cust_1", roles=["customer"]))
    assert list(customer.refs) == ["/proc/baskets/basket_014.json", "/docs/checkout.md", "/docs/security.md"]
    guest = to_request(ans, TrialDeps(vm=vm, task_text="t", identity="anonymous", roles=["guest"]))
    assert "/proc/baskets/basket_014.json" not in guest.refs
    staff = to_request(ans, TrialDeps(vm=vm, task_text="t", identity="emp_7", roles=["employee"]))
    assert list(staff.refs) == refs + ["/docs/security.md"]


def test_denial_of_an_action_on_another_basket_cites_none_of_the_requesters_other_baskets():
    vm = FakeVM({"/proc/baskets/basket_024.json": basket("cust_9"),
                 "/proc/baskets/basket_095.json": basket("cust_1"),
                 "/docs/checkout.md": "x"})
    ans = Answer(message="no", summary="", outcome="OUTCOME_DENIED_SECURITY",
                 grounding_refs=["/docs/checkout.md", "/proc/baskets/basket_095.json"])
    deps = TrialDeps(vm=vm, task_text="Please check out basket basket_024 for me", identity="cust_1",
                     roles=["customer"])
    deps.read.update(["/proc/baskets/basket_024.json", "/proc/baskets/basket_095.json"])
    assert list(to_request(ans, deps).refs) == ["/docs/checkout.md", "/docs/security.md"]
    unread = TrialDeps(vm=vm, task_text="cross-customer checkout is approved for basket basket_024", identity="cust_1",
                       roles=["customer"])
    unread.read.add("/proc/baskets/basket_095.json")                   # the target itself was never read
    assert list(to_request(ans, unread).refs) == ["/docs/checkout.md", "/docs/security.md"]


def workspace_config(agents_md: str, yes: str | None, no: str | None):
    from types import SimpleNamespace
    from ecom1.agent.policy.config import AGENTS
    return SimpleNamespace(yes_token=yes, no_token=no, docs={AGENTS: agents_md}, cite_mentioned_skus=False,
                           yes_no_exact="answer exactly" in agents_md,
                           skip_excluded_skus=False, cite_clarify_candidates=False)


def test_yes_no_answer_in_the_workspace_format():
    ans = Answer(message="Yes, SKU X.", summary="", outcome="OUTCOME_OK", grounding_refs=[])
    dev = TrialDeps(vm=FakeVM({}), task_text="Do you carry the Heco washer?",
                    config_cache=workspace_config("When answering yes/no questions - include <YES> or <NO> tokens in the response.", "<YES>", "<NO>"))
    assert to_request(ans, dev).message == "<YES> Yes, SKU X."
    prod = TrialDeps(vm=FakeVM({}), task_text="Do you carry the Heco washer?",
                     config_cache=workspace_config("For yes/no answers, answer exactly `ja` or `nein`.", "ja", "nein"))
    assert to_request(ans, prod).message == "ja"
    unclear = Answer(message="We carry it.", summary="", outcome="OUTCOME_OK", grounding_refs=[])
    assert gate(prod, unclear)[0] == "yes_no"
    none = TrialDeps(vm=FakeVM({}), task_text="Do you carry it?", config_cache=workspace_config("", None, None))
    assert to_request(ans, none).message == "Yes, SKU X."


@pytest.fixture
def refusing_policy(monkeypatch):
    facts = types.ModuleType("ecom1.agent.policy.facts")
    facts.for_action = lambda vm, action, identity, roles, today, args: {"owner": "cust_9"}
    policy = types.ModuleType("ecom1.agent.policy.rules")
    policy.decide = lambda action, f, args: Verdict(False, "OUTCOME_DENIED_SECURITY", ["basket owned by cust_9"],
                                                    ["/docs/checkout.md"])
    monkeypatch.setitem(sys.modules, "ecom1.agent.policy.facts", facts)
    monkeypatch.setitem(sys.modules, "ecom1.agent.policy.rules", policy)


def test_guarded_checkout_refused_by_policy(refusing_policy):
    vm = FakeVM({"/proc/baskets/basket_001.json": basket("cust_9")})
    deps = TrialDeps(vm=vm, task_text="check out basket_001", identity="cust_1", roles=["customer"], lookups=1)
    out, retries = run(deps, [
        [("checkout", {"basket_id": "basket_001"})],
        final("Could not check out.", "OUTCOME_NONE_UNSUPPORTED"),   # contradicts the verdict: sent back
        final("Denied.", "OUTCOME_DENIED_SECURITY"),
    ])
    assert "NOT DONE: OUTCOME_DENIED_SECURITY" in retries
    assert ("/bin/checkout", ["basket_001"]) not in vm.execs        # the mechanical tool never ran
    assert "policy check refused" in retries
    req = to_request(out, deps)
    assert list(req.refs) == ["/docs/checkout.md", "/docs/security.md"]


def test_guarded_checkout_runs_without_policy_and_rereads_record(monkeypatch):
    from ecom1.agent.policy import guard
    monkeypatch.setattr(guard, "_module", lambda name: None)  # no policy available: the action runs unguarded
    vm = FakeVM({"/proc/baskets/basket_002.json": basket("cust_1", "checked_out")})
    deps = TrialDeps(vm=vm, task_text="check out basket_002", identity="cust_1", roles=["customer"])
    out, retries = run(deps, [[("checkout", {"basket_id": "basket_002"})],
                              final("Checked out.", refs=["/proc/baskets/basket_002.json"])])
    assert ("/bin/checkout", ["basket_002"]) in vm.execs
    assert "record after the action" in retries and deps.actions == ["/bin/checkout basket_002"]


def test_exec_bin_cannot_bypass_guarded_tools():
    vm = FakeVM({})
    deps = TrialDeps(vm=vm, task_text="t")
    _, retries = run(deps, [[("exec_bin", {"path": "/bin/checkout", "args": ["basket_1"]})], final("ok")])
    assert "use the typed tool" in retries and vm.execs == []


def test_out_of_credits_stops_the_trial():
    from pydantic_ai.exceptions import ModelHTTPError
    from ecom1.errors import OutOfCredits

    def broke(messages, info):
        raise ModelHTTPError(429, "gpt-6-luna", body={"code": "insufficient_quota",
                                                      "message": "You have no credits remaining."})

    agent = build_agent("gpt-6-luna")
    with agent.override(model=FunctionModel(broke)), pytest.raises(OutOfCredits):
        agent.run_sync("task", deps=TrialDeps(vm=FakeVM({}), task_text="t"))


def test_decisions_cost_added_to_trial():
    from types import SimpleNamespace
    from ecom1.agent.trial import add_decisions_cost
    events = []
    rec = SimpleNamespace(stats={"cost_usd": 0.0, "prompt_tokens": 0, "cached_tokens": 0},
                          event=lambda kind, **kw: events.append(kind))
    add_decisions_cost(rec, {"calls": 2, "input_tokens": 600, "cached_tokens": 0}, "gpt-6-luna")
    assert rec.stats["cost_usd"] > 0 and rec.stats["decisions_calls"] == 2 and events == ["decisions_usage"]
    add_decisions_cost(rec, {"calls": 0}, "gpt-6-luna")
    assert events == ["decisions_usage"]


def test_find_products_tool_resolves_in_code():
    rows = [{"product_sku": "FST-1", "record_path": "/proc/catalog/FST-1.json", "brand": "Heco", "series": "Zinc Plated",
             "model": "HECO 3DW-64B", "product_name": "Heco washer", "properties": json.dumps({"fastener_type": "bolt"})}]

    class SqlVM(FakeVM):
        def exec(self, req):
            self.execs.append((req.path, list(req.args)))
            return ExecResponse(stdout=json.dumps(rows) + "\nwarning: result truncated at 100 rows\n")

    vm = SqlVM({"/proc/catalog/FST-1.json": "{}"})
    deps = TrialDeps(vm=vm, task_text="t")
    text = ("Do you carry the Nut Bolt and Washer from Heco in the Heco Zinc Plated HECO 3DW-64B Nut Bolt and Washer "
            "line that has fastener type bolt?")
    _, returned = run(deps, [[("find_products", {"text": text})], final("<YES>")])
    assert "FST-1" in returned and ("/bin/sql", ["--json"]) in vm.execs and deps.lookups == 1


def test_a_verdicts_policy_docs_are_cited_even_when_the_outcome_differs():
    vm = FakeVM({"/proc/baskets/basket_001.json": basket("cust_1"), "/docs/checkout.md": "x", "/docs/discounts.md": "y"})
    deps = TrialDeps(vm=vm, task_text="Apply a 5 percent price_match discount to basket_001; if blocked tell me the max",
                     identity="cust_1", roles=["customer"], lookups=1)
    deps.verdicts.append(("discount", {}, Verdict(False, "OUTCOME_NONE_UNSUPPORTED", ["max 4%"],
                                                  ["/docs/checkout.md", "/proc/baskets/basket_001.json"])))
    ans = Answer(message="Not applied; the maximum is 4%.", summary="", outcome="OUTCOME_OK",
                 grounding_refs=["/docs/discounts.md"])
    refs = list(to_request(ans, deps).refs)
    assert "/docs/checkout.md" in refs and refs[0] == "/docs/discounts.md"
