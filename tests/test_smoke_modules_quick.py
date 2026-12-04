"""scripts/smoke_test_modules.py --quick: one step per module for the check after each deploy.

The full chain ran on every deploy until 2026-12-04 and was two thirds of the hosted
server's calls; --quick keeps one call per module, with no step that needs an earlier
step's result.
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


def test_every_module_gets_exactly_one_step_with_fixed_arguments():
    quick = smoke.quick_steps(smoke.STEPS)
    modules = [step.module for step in quick]
    assert sorted(modules) == sorted({step.module for step in smoke.STEPS})
    assert len(modules) == len(set(modules))
    assert not any(callable(step.args) for step in quick)
    assert len(quick) < len(smoke.STEPS) / 3


def test_a_step_that_answers_wins_over_an_earlier_refusal():
    steps = [
        Step("a", "a_refuse", {"x": 1}, expect_error="bad"),
        Step("a", "a_chained", lambda ctx: ctx["a_first"]),
        Step("a", "a_answer", {"x": 2}),
        Step("a", "a_later", {"x": 3}),
    ]
    assert [step.tool for step in smoke.quick_steps(steps)] == ["a_answer"]


def test_a_module_with_only_refusals_keeps_its_first_refusal():
    steps = [
        Step("b", "b_refuse", {"x": 1}, expect_error="bad"),
        Step("b", "b_refuse_again", {"x": 2}, expect_error="worse"),
    ]
    assert [step.tool for step in smoke.quick_steps(steps)] == ["b_refuse"]
