"""Offline checks of the baseline agent's schema and rendering (no API calls)."""

from bitgn.vm.ecom.ecom_pb2 import ExecResponse, Outcome

from ecom1.baselines.sample import OUTCOME_BY_NAME, NextStep, Req_Exec, format_result


def test_outcomes_map_to_runtime_enum():
    assert OUTCOME_BY_NAME["OUTCOME_OK"] == Outcome.OUTCOME_OK
    assert len(OUTCOME_BY_NAME) == 5


def test_exec_renders_sql_heredoc_and_exit_code():
    cmd = Req_Exec(tool="exec", path="/bin/sql", stdin="select 1;")
    out = format_result(cmd, ExecResponse(stdout="1\n", exit_code=2))
    assert out.startswith("/bin/sql <<'SQL'\nselect 1;\nSQL") and "[exit 2]" in out


def test_next_step_schema_builds():
    assert "function" in NextStep.model_json_schema()["properties"]
