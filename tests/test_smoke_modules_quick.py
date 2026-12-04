"""scripts/smoke_test_modules.py --quick: one step per tool for the check after each deploy.

The full chain ran on every deploy until 2026-12-04 and was two thirds of the hosted
server's calls; --quick keeps one call per tool, with no step that needs an earlier
step's result. Per tool, not per module: a module's tools often read different files
or hosts, and one blocked only from Azure must still show.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("smoke_modules", SCRIPTS / "smoke_test_modules.py")
assert spec is not None and spec.loader is not None
smoke = importlib.util.module_from_spec(spec)
# Registered before it runs: its dataclasses look their module up by name.
sys.modules["smoke_modules"] = smoke
spec.loader.exec_module(smoke)

Step = smoke.Step


def test_every_module_and_answering_tool_is_called_once_with_fixed_arguments():
    quick = smoke.quick_steps(smoke.STEPS)
    tools = [step.tool for step in quick]
    assert len(tools) == len(set(tools))
    assert {step.module for step in quick} == {step.module for step in smoke.STEPS}
    answering = {
        step.tool for step in smoke.STEPS if step.expect_error is None and not callable(step.args)
    }
    assert answering <= set(tools)
    assert not any(callable(step.args) for step in quick)


def test_each_tool_keeps_its_first_answer_and_skips_refusals_and_chained_steps():
    steps = [
        Step("a", "a_one", {"x": 1}, expect_error="bad"),
        Step("a", "a_one", lambda ctx: ctx["a_two"]),
        Step("a", "a_one", {"x": 2}),
        Step("a", "a_one", {"x": 3}),
        Step("a", "a_two", {"x": 4}),
    ]
    quick = smoke.quick_steps(steps)
    assert [(step.tool, step.args) for step in quick] == [("a_one", {"x": 2}), ("a_two", {"x": 4})]


def test_a_module_with_only_refusals_keeps_its_first_refusal():
    steps = [
        Step("b", "b_refuse", {"x": 1}, expect_error="bad"),
        Step("b", "b_refuse_again", {"x": 2}, expect_error="worse"),
    ]
    assert [step.tool for step in smoke.quick_steps(steps)] == ["b_refuse"]
