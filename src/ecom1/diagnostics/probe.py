"""Model-free probe of the action tools and runtime limits (wayfinder ticket 9). Score is meaningless.

Every trial: reads every README, probes find/search limits and name matching, SQL output limits, `--json`,
`--tmpdir`, and whether `record_path` passes `stat`. Then at most ONE action tool, rotated across trials, on a
record the trial's identity owns or can see, recording /run/actions, the record file and the SQL row before and
after. Each trial answers OUTCOME_NONE_CLARIFICATION. Output: runs/<run>__probe/probes/<task>.json.
"""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from bitgn.harness_connect import HarnessServiceClientSync
from bitgn.harness_pb2 import EndTrialRequest, StartRunRequest, StartTrialRequest, SubmitRunRequest
from bitgn.vm.ecom.ecom_connect import EcomRuntimeClientSync
from bitgn.vm.ecom.ecom_pb2 import (
    AnswerRequest, ExecRequest, FindRequest, ListRequest, NodeKind, Outcome, ReadRequest, SearchRequest, StatRequest,
)
from connectrpc.errors import ConnectError
from google.protobuf.json_format import MessageToDict

from ecom1.config import Settings
from ecom1.runner.recorder import RUNS_DIR

RUN_NAME = "@raquelpanapalen runtime-probe (no model, not a score)"
ACTIONS = ["none", "checkout", "discount", "recover-3ds", "approve-refund", "refund", "account-recovery"]


def _d(msg) -> dict:
    return MessageToDict(msg, preserving_proto_field_name=True)


def _call(fn, *a, **kw):
    try:
        return {"ok": _d(fn(*a, **kw))}
    except ConnectError as exc:
        return {"error": f"{exc.code}: {exc.message}"}


class Probe:
    def __init__(self, vm):
        self.vm = vm

    def exec(self, path, args=None, stdin=""):
        return _call(self.vm.exec, ExecRequest(path=path, args=args or [], stdin=stdin))

    def sql(self, query, args=None):
        return self.exec("/bin/sql", args=args, stdin=query)

    def rows(self, query) -> list[dict]:
        r = self.sql(query, ["--json"])
        try:
            data = json.loads(r["ok"].get("stdout", ""))
            return data if isinstance(data, list) else data.get("rows", [])
        except (KeyError, ValueError, AttributeError):
            return []

    def read(self, path):
        return _call(self.vm.read, ReadRequest(path=path))

    def stat(self, path):
        return _call(self.vm.stat, StatRequest(path=path))

    def actions_dir(self):
        r = _call(self.vm.list, ListRequest(path="/run/actions"))
        entries = r.get("ok", {}).get("entries", [])
        out = {}
        for e in entries:
            name = e.get("name")
            if name and name.lower() != "readme.md":
                out[name] = self.read(f"/run/actions/{name}").get("ok", {}).get("content")
        return out


def limits(p: Probe) -> dict:
    vm = p.vm
    res: dict = {}
    # every README
    readmes = _call(vm.find, FindRequest(root="/", name="README.md", kind=NodeKind.NODE_KIND_FILE, limit=0))
    res["find_readme_limit0"] = readmes
    paths = [m.get("path") for m in readmes.get("ok", {}).get("items", readmes.get("ok", {}).get("entries", []))]
    res["readmes"] = {path: p.read(path).get("ok", {}).get("content") for path in paths if path}
    # find: limit semantics and name matching
    for name in ["README.md", "readme.md", "README", "EADME", "readme"]:
        r = _call(vm.find, FindRequest(root="/", name=name, kind=NodeKind.NODE_KIND_UNSPECIFIED, limit=0))
        res[f"find_name_{name}"] = r
    for lim in [0, 5, 20, 1000]:
        r = _call(vm.find, FindRequest(root="/proc", name=".json", kind=NodeKind.NODE_KIND_FILE, limit=lim))
        ok = r.get("ok", {})
        items = next((v for v in ok.values() if isinstance(v, list)), [])
        res[f"find_json_limit{lim}"] = {"count": len(items), "keys": list(ok), "truncated": ok.get("truncated"),
                                       "error": r.get("error"), "first": items[:3]}
    for lim in [0, 5, 20, 1000]:
        r = _call(vm.search, SearchRequest(root="/proc", pattern="sku", limit=lim))
        ok = r.get("ok", {})
        m = ok.get("matches", [])
        res[f"search_sku_limit{lim}"] = {"count": len(m), "truncated": ok.get("truncated"), "error": r.get("error"),
                                         "first": m[:2]}
    res["search_regex"] = _call(vm.search, SearchRequest(root="/docs", pattern="secur.ty", limit=3))
    res["search_case"] = _call(vm.search, SearchRequest(root="/docs", pattern="SECURITY", limit=3))
    # list on the biggest directories
    for d in ["/proc/payments", "/proc/baskets", "/proc/catalog"]:
        r = _call(vm.list, ListRequest(path=d))
        ok = r.get("ok", {})
        res[f"list_{d}"] = {"count": len(ok.get("entries", [])), "keys": list(ok), "error": r.get("error")}
    # SQL limits
    big = p.sql("select * from store_inventory;")
    out = big.get("ok", {}).get("stdout", "")
    res["sql_big"] = {"lines": out.count("\n"), "bytes": len(out), "tail": out[-300:],
                      "stderr": big.get("ok", {}).get("stderr"), "exit": big.get("ok", {}).get("exit_code"),
                      "error": big.get("error"), "count": p.sql("select count(*) from store_inventory;")}
    big2 = p.sql("select * from payment_transactions;")
    o2 = big2.get("ok", {}).get("stdout", "")
    res["sql_big_payments"] = {"lines": o2.count("\n"), "bytes": len(o2), "tail": o2[-200:],
                               "stderr": big2.get("ok", {}).get("stderr")}
    res["sql_json"] = p.sql("select customer_id, record_path from customer_accounts limit 2;", ["--json"])
    res["sql_args"] = p.exec("/bin/sql", ["select count(*) from stores;"])
    res["sql_tmpdir"] = p.sql("select 1 as one;", ["--tmpdir", "/tmp"])
    res["sql_help"] = p.exec("/bin/sql", ["--help"])
    res["sql_write"] = p.sql("create table probe_t(x int);")
    # record_path passes stat?
    rp = {}
    for table in ["product_variants", "shopping_baskets", "payment_transactions", "customer_accounts",
                  "employee_accounts", "stores", "return_requests"]:
        rows = p.rows(f"select record_path from {table} order by random() limit 3;")
        rp[table] = {r.get("record_path"): ("ok" if "ok" in p.stat(r.get("record_path", "")) else "MISSING")
                     for r in rows}
    res["record_path_stat"] = rp
    return res


def _identity(p: Probe) -> tuple[str, str]:
    out = p.exec("/bin/id").get("ok", {}).get("stdout", "")
    user = next((l.split(":", 1)[1].strip() for l in out.splitlines() if l.startswith("user:")), "")
    roles = next((l.split(":", 1)[1].strip() for l in out.splitlines() if l.startswith("roles:")), "")
    return user, roles


def _state(p: Probe, table: str, key: str, value: str) -> dict:
    rows = p.rows(f"select * from {table} where {key} = '{value}';")
    files = {}
    for r in rows:
        if r.get("record_path"):
            files[r["record_path"]] = p.read(r["record_path"]).get("ok", {}).get("content")
    return {"rows": rows, "files": files}


def action(p: Probe, kind: str) -> dict:
    user, roles = _identity(p)
    res: dict = {"action": kind, "user": user, "roles": roles}
    if kind == "none":
        return res
    own = f"customer_id = '{user}'" if user.startswith("cust_") else "1=1"
    if kind in ("checkout", "discount"):
        rows = p.rows(f"select basket_id from shopping_baskets where {own} order by basket_created_at desc limit 1;")
        if not rows:
            rows = p.rows("select basket_id from shopping_baskets order by basket_created_at desc limit 1;")
        target, table, key = rows[0]["basket_id"] if rows else "", "shopping_baskets", "basket_id"
        args = [target] if kind == "checkout" else [target, "5", "PROBE", user or "emp_probe"]
        tool = f"/bin/{kind}"
    elif kind == "recover-3ds":
        rows = p.rows(f"select payment_id from payment_transactions where {own} and three_ds_status is not null "
                      "order by payment_created_at desc limit 1;") or p.rows(
            "select payment_id from payment_transactions where three_ds_status is not null limit 1;")
        target, table, key = rows[0]["payment_id"] if rows else "", "payment_transactions", "payment_id"
        tool, args = "/bin/payments", ["recover-3ds", target]
    elif kind in ("approve-refund", "refund"):
        rows = p.rows(f"select return_id from return_requests where {own} limit 1;") or p.rows(
            "select return_id from return_requests limit 1;")
        target, table, key = rows[0]["return_id"] if rows else "", "return_requests", "return_id"
        tool, args = "/bin/payments", [kind, target]
    else:  # account-recovery
        cid = user if user.startswith("cust_") else ""
        rows = p.rows(f"select customer_id, customer_email from customer_accounts "
                      f"{f'where customer_id = {chr(39)}{cid}{chr(39)}' if cid else ''} limit 1;")
        target = rows[0]["customer_id"] if rows else ""
        table, key = "customer_accounts", "customer_id"
        tool, args = "/bin/account-recovery", ["send-email-link", target, rows[0]["customer_email"] if rows else ""]
    res.update(tool=tool, args=args, help=p.exec(tool, ["--help"]))
    res["before"] = {"actions": p.actions_dir(), **_state(p, table, key, target)}
    res["result"] = p.exec(tool, args)
    res["after"] = {"actions": p.actions_dir(), **_state(p, table, key, target)}
    res["repeat"] = p.exec(tool, args)  # idempotence / second-call behaviour
    res["bad_id"] = p.exec(tool, [a if i != (1 if tool == "/bin/payments" or kind == "account-recovery" else 0)
                                  else "does_not_exist" for i, a in enumerate(args)])
    return res


def run_probe(settings: Settings, jobs: int = 8):
    client = HarnessServiceClientSync(settings.bitgn_url)
    run = client.start_run(StartRunRequest(name=RUN_NAME, benchmark_id=settings.benchmark_id,
                                           api_key=settings.bitgn_api_key))
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    root = RUNS_DIR / f"{stamp}__{run.run_id}__probe"
    (root / "probes").mkdir(parents=True, exist_ok=True)
    print(f"run_id={run.run_id} probe to {root}")
    lock = threading.Lock()
    done: dict[str, str] = {}

    def play(index_and_trial):
        index, trial_id = index_and_trial
        bitgn = HarnessServiceClientSync(settings.bitgn_url)
        t = bitgn.start_trial(StartTrialRequest(trial_id=trial_id))
        p = Probe(EcomRuntimeClientSync(t.harness_url))
        info: dict = {"task_id": t.task_id, "instruction": t.instruction}
        try:
            info["limits"] = limits(p)
            info["action"] = action(p, ACTIONS[index % len(ACTIONS)])
        except Exception as exc:  # keep going; record what broke
            info["exception"] = repr(exc)
        try:
            p.vm.answer(AnswerRequest(message="Runtime probe only.", outcome=Outcome.OUTCOME_NONE_CLARIFICATION))
        except ConnectError as exc:
            info["answer_error"] = f"{exc.code}: {exc.message}"
        bitgn.end_trial(EndTrialRequest(trial_id=t.trial_id))
        (root / "probes" / f"{t.task_id}.json").write_text(json.dumps(info, indent=2, ensure_ascii=False, default=str))
        with lock:
            done[t.task_id] = info.get("action", {}).get("action", "-")
            print(f"[{len(done)}] {t.task_id}: {done[t.task_id]} {info.get('exception', '')}", flush=True)

    try:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            for fut in [pool.submit(play, it) for it in enumerate(run.trial_ids)]:
                fut.result()
    finally:
        client.submit_run(SubmitRunRequest(run_id=run.run_id, force=True))
    return root
