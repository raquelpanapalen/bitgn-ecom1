"""plan_dispatch: code plans the wave (agent/dispatch.py); the model only returns the JSON it gets."""

import re

from bitgn.vm.ecom.ecom_pb2 import ReadRequest
from pydantic_ai import FunctionToolset, RunContext

from ecom1.agent import dispatch
from ecom1.agent.deps import TrialDeps

dispatch_tools: FunctionToolset[TrialDeps] = FunctionToolset()


def wave_files(wave_text: str, wave_path: str) -> tuple[str, str, str | None]:
    """(packages path, lanes path, policy doc path) named in a wave file; the TSVs default to its own folder."""
    folder = wave_path.rsplit("/", 1)[0]
    pk = re.search(r"packages?\s*:\s*`?(\S+?\.tsv)", wave_text, re.I)
    ln = re.search(r"lanes?\s*:\s*`?(\S+?\.tsv)", wave_text, re.I)
    doc = re.search(r"(/\S+?\.md)", wave_text)
    return (pk.group(1) if pk else f"{folder}/packages.tsv", ln.group(1) if ln else f"{folder}/lanes.tsv",
            doc.group(1) if doc else None)


@dispatch_tools.tool
def plan_dispatch(ctx: RunContext[TrialDeps], wave_path: str) -> str:
    """Plan a dispatch wave in code, given the wave `.md` file the request points to. Returns the exact JSON to give
    as the answer message (one assignment per package: route of lane ids, priority) and the files to cite."""
    vm, deps = ctx.deps.vm, ctx.deps
    wave_text = vm.read(ReadRequest(path=wave_path)).content
    packages_path, lanes_path, doc = wave_files(wave_text, wave_path)
    packages = dispatch.parse_packages(vm.read(ReadRequest(path=packages_path)).content)
    lanes = dispatch.parse_lanes(vm.read(ReadRequest(path=lanes_path)).content)
    result = dispatch.plan(packages, lanes)
    cited = [wave_path, packages_path, lanes_path] + ([doc] if doc else [])
    deps.read.update(cited)
    deps.seen.update(cited)
    deps.lookups += 1
    late = [pid for pid, t in result.arrivals.items()
            if t is None or t > next(p.due for p in packages if p.id == pid)]
    deps.checks.append({"plan_dispatch": wave_path, "packages": len(packages), "lanes": len(lanes),
                        "expected_profit_cents": round(result.expected_profit), "late_or_missed": late})
    return ("Answer message: EXACTLY this JSON object, nothing else:\n" + result.to_json()
            + "\n\nCite: " + ", ".join(cited)
            + f"\n(expected net profit {result.expected_profit / 100:.2f}; late or unroutable: {late or 'none'})")
