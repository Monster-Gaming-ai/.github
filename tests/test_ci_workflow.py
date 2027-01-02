"""Validate CI workflow gates profile and template regressions on merge."""

import json
import re
import subprocess
import sys
from pathlib import Path

import yaml
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "validate.yml"
ISSUE_FORMS_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "validate-issue-forms.yml"


def _workflow_triggers(workflow: dict) -> dict:
    """PyYAML parses unquoted `on` as boolean True."""
    triggers = workflow.get("on", workflow.get(True))
    assert isinstance(triggers, dict), "workflow must declare trigger events"
    return triggers


def test_validate_workflow_runs_on_pull_request_and_main_push():
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    triggers = _workflow_triggers(workflow)

    assert "pull_request" in triggers
    assert triggers["push"]["branches"] == ["main"]


def test_validate_workflow_pull_request_triggers_on_all_branches():
    """PR validation must run on every branch, not only main-targeting PRs."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    triggers = _workflow_triggers(workflow)

    pull_request_trigger = triggers["pull_request"]
    assert pull_request_trigger is None or pull_request_trigger == {}


def test_validate_workflow_executes_pytest():
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    test_job = workflow["jobs"]["test"]

    step_names = [step.get("name", "") for step in test_job["steps"]]
    run_commands = [step.get("run", "") for step in test_job["steps"] if "run" in step]

    assert any("pytest" in command for command in run_commands)
    assert any("requirements-dev.txt" in command for command in run_commands)
    assert "Install test dependencies" in step_names
    assert "Run validation tests" in step_names


def test_validate_workflow_pins_python_version():
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    setup_python = next(
        step for step in workflow["jobs"]["test"]["steps"] if step.get("uses", "").startswith("actions/setup-python")
    )

    assert setup_python["with"]["python-version"] == "3.12"
    assert setup_python["with"]["cache"] == "pip"


def test_validate_workflow_has_display_name():
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    assert workflow.get("name") == "Validate org profile"


def test_validate_workflow_declares_lowercase_on_key_for_github_actions():
    """GitHub Actions requires the literal `on:` key; PyYAML treats `On:` as boolean True so parsed checks miss it."""
    workflow_text = WORKFLOW_PATH.read_text(encoding="utf-8")
    assert re.search(r"^on:\s*$", workflow_text, re.MULTILINE)


def test_validate_workflow_uses_checkout_and_pip_cache_path():
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["test"]["steps"]

    checkout = next(step for step in steps if step.get("uses", "").startswith("actions/checkout"))
    setup_python = next(step for step in steps if step.get("uses", "").startswith("actions/setup-python"))

    assert checkout["uses"] == "actions/checkout@v4"
    assert setup_python["with"]["cache-dependency-path"] == "requirements-dev.txt"


def test_validate_workflow_job_runs_on_ubuntu_latest():
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    assert workflow["jobs"]["test"]["runs-on"] == "ubuntu-latest"


def test_requirements_dev_lists_pytest_and_pyyaml():
    requirements = (REPO_ROOT / "requirements-dev.txt").read_text(encoding="utf-8")

    assert "pytest" in requirements
    assert "PyYAML" in requirements


def test_requirements_dev_pins_compatible_major_versions():
    requirements = (REPO_ROOT / "requirements-dev.txt").read_text(encoding="utf-8")

    assert "pytest>=8.0,<9" in requirements
    assert "PyYAML>=6.0,<7" in requirements


CANONICAL_REQUIREMENTS_DEV = """\
pytest>=8.0,<9
PyYAML>=6.0,<7
"""


def test_requirements_dev_matches_canonical_document():
    """Full-document guard — blank lines or extra pins change CI without failing substring checks."""
    requirements = (REPO_ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert requirements == CANONICAL_REQUIREMENTS_DEV


def test_validate_workflow_has_single_test_job():
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))

    assert set(workflow["jobs"].keys()) == {"test"}


def test_validate_workflow_uses_setup_python_v5():
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    setup_python = next(
        step for step in workflow["jobs"]["test"]["steps"] if step.get("uses", "").startswith("actions/setup-python")
    )

    assert setup_python["uses"] == "actions/setup-python@v5"


def test_validate_workflow_actions_pin_major_version_tags():
    """Floating action refs (@main) break CI silently when upstream releases change."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    action_steps = [
        step["uses"]
        for step in workflow["jobs"]["test"]["steps"]
        if step.get("uses", "").startswith("actions/")
    ]

    assert action_steps, "workflow must use GitHub Actions for checkout and setup"
    for action_ref in action_steps:
        assert "@v" in action_ref, f"action must pin a major version tag, not float: {action_ref!r}"
        assert "@main" not in action_ref
        assert "@master" not in action_ref


def test_validate_workflow_pytest_uses_quiet_flag():
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    run_commands = [
        step.get("run", "")
        for step in workflow["jobs"]["test"]["steps"]
        if "run" in step
    ]

    assert any(command.strip() == "pytest -q" for command in run_commands)


def test_validate_workflow_steps_follow_setup_order():
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["test"]["steps"]

    checkout_idx = next(
        i for i, step in enumerate(steps) if step.get("uses", "").startswith("actions/checkout")
    )
    setup_python_idx = next(
        i for i, step in enumerate(steps) if step.get("uses", "").startswith("actions/setup-python")
    )
    install_idx = next(i for i, step in enumerate(steps) if step.get("name") == "Install test dependencies")
    pytest_idx = next(i for i, step in enumerate(steps) if step.get("name") == "Run validation tests")

    assert checkout_idx < setup_python_idx < install_idx < pytest_idx


def test_validate_workflow_pip_install_uses_requirements_file():
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    install_step = next(
        step for step in workflow["jobs"]["test"]["steps"]
        if step.get("name") == "Install test dependencies"
    )

    assert install_step["run"].strip() == "pip install -r requirements-dev.txt"


def test_workflows_directory_lists_expected_ci_gates():
    """Unexpected workflows add drift; both pytest and issue-form gates must stay pinned."""
    workflows_dir = REPO_ROOT / ".github" / "workflows"
    workflow_files = sorted(path.name for path in workflows_dir.glob("*.yml"))

    assert workflow_files == ["validate-issue-forms.yml", "validate.yml"]


def test_github_directory_has_only_expected_entries():
    """Unexpected .github files (dependabot, CODEOWNERS) bypass or duplicate CI gates."""
    entries = sorted(path.name for path in (REPO_ROOT / ".github").iterdir())

    assert entries == ["ISSUE_TEMPLATE", "PULL_REQUEST_TEMPLATE.md", "workflows"]


EXPECTED_TEST_MODULES = (
    "test_ci_workflow.py",
    "test_community_health.py",
    "test_issue_templates.py",
    "test_profile_readme.py",
    "test_profile_regression.py",
)


def test_validation_suite_includes_all_expected_test_modules():
    """Coverage automation must keep module boundaries — missing files silently drop guards."""
    tests_dir = REPO_ROOT / "tests"
    present = sorted(path.name for path in tests_dir.glob("*.py"))

    assert present == list(EXPECTED_TEST_MODULES)


EXPECTED_VALIDATION_TEST_COUNT = 1216

EXPECTED_NODE_TEST_COUNT = 4


def _parse_node_test_summary_count(output: str) -> int | None:
    """Node --test reporter: '#' on older Node, U+2139 (ℹ) on Node 24+ runners."""
    normalized = output.replace("\r\n", "\n").replace("\r", "\n")
    match = re.search(
        r"^(?:\ufeff)?[#ℹ] tests (0|[1-9]\d*)\s*$",
        normalized,
        re.MULTILINE,
    )
    return int(match.group(1)) if match else None


def test_parse_node_test_summary_count_accepts_hash_and_info_prefix():
    assert _parse_node_test_summary_count("# tests 4\n") == 4
    assert _parse_node_test_summary_count("ℹ tests 4\n") == 4
    assert _parse_node_test_summary_count("# tests 0\n") == 0
    assert _parse_node_test_summary_count("no summary\n") is None


def test_parse_node_test_summary_count_rejects_empty_stdout():
    assert _parse_node_test_summary_count("") is None


@pytest.mark.parametrize(
    "output,expected",
    [
        ("# tests 42\n", 42),
        ("ℹ tests 1203\n", 1203),
    ],
)
def test_parse_node_test_summary_count_accepts_multi_digit_counts(output: str, expected: int):
    """Counts use (0|[1-9]\\d*) — double-digit and suite-sized totals must still parse."""
    assert _parse_node_test_summary_count(output) == expected


@pytest.mark.parametrize(
    "summary_line",
    ["# tests 4", "ℹ tests 4"],
)
def test_parse_node_test_summary_count_handles_crlf_stdout(summary_line: str):
    """npm/TAP output may use CRLF — MULTILINE anchors must still find the summary line."""
    output = f"TAP version 13\r\n# Subtest: x\r\nok 1 - x\r\n{summary_line}\r\n# pass 4\r\n"
    assert _parse_node_test_summary_count(output) == 4


@pytest.mark.parametrize(
    "summary_line",
    ["\ufeff# tests 4", "\ufeffℹ tests 4"],
)
def test_parse_node_test_summary_count_handles_utf8_bom_on_crlf_summary_in_tap_stdout(summary_line: str):
    """Windows npm may emit CRLF TAP with a BOM-prefixed summary — both must survive one parse."""
    output = f"TAP version 13\r\n# Subtest: x\r\nok 1 - x\r\n{summary_line}\r\n# pass 4\r\n"
    assert _parse_node_test_summary_count(output) == 4


@pytest.mark.parametrize(
    "output",
    [
        "\ufeff# tests 4\n",
        "TAP version 13\n\ufeffℹ tests 4\n",
    ],
)
def test_parse_node_test_summary_count_accepts_utf8_bom_before_summary_prefix(output: str):
    """Windows tooling may emit a UTF-8 BOM before the summary line — ignore it, not TAP noise."""
    assert _parse_node_test_summary_count(output) == 4


def test_parse_node_test_summary_count_rejects_ascii_i_prefix():
    """Node 24+ uses U+2139 (ℹ), not a bare ASCII i — accepting the wrong glyph would hide reporter drift."""
    assert _parse_node_test_summary_count("i tests 4\n") is None


@pytest.mark.parametrize(
    "output",
    [
        "ℹ\ufe0f tests 4\n",
    ],
)
def test_parse_node_test_summary_count_rejects_emoji_variation_selector_on_prefix(output: str):
    """Node reporters emit U+2139 INFORMATION SOURCE alone — emoji presentation must not satisfy the harness."""
    assert _parse_node_test_summary_count(output) is None


@pytest.mark.parametrize(
    "summary_line",
    ["# tests 4", "ℹ tests 4"],
)
def test_parse_node_test_summary_count_finds_summary_with_cr_only_line_endings_in_tap_stdout(
    summary_line: str,
):
    """Legacy CR-only stdout (no LF) must still expose a line-start summary for MULTILINE parsing."""
    output = f"TAP version 13\r# Subtest: x\r ok 1 - x\r{summary_line}\r# pass 4\r"
    assert _parse_node_test_summary_count(output) == 4


@pytest.mark.parametrize(
    "summary_line",
    ["# tests 4", "ℹ tests 4"],
)
def test_parse_node_test_summary_count_finds_summary_in_cr_only_tap_without_trailing_newline(
    summary_line: str,
):
    """CR-only npm buffers may omit the final newline — normalization must still anchor the summary."""
    output = f"TAP version 13\r# Subtest: x\r ok 1 - x\r{summary_line}\r# pass 4"
    assert _parse_node_test_summary_count(output) == 4


@pytest.mark.parametrize(
    "summary_line",
    ["# tests 4   ", "ℹ tests 4\t"],
)
def test_parse_node_test_summary_count_accepts_trailing_whitespace_before_eol(summary_line: str):
    """Node reporters may pad before EOL — \\s*$ must accept benign trailing space without swallowing TAP garbage."""
    assert _parse_node_test_summary_count(f"{summary_line}\n") == 4


@pytest.mark.parametrize(
    "summary_line",
    ["# tests 4   ", "ℹ tests 4\t"],
)
def test_parse_node_test_summary_count_accepts_trailing_whitespace_on_crlf_summary(summary_line: str):
    output = f"TAP version 13\r\nok 1 - x\r\n{summary_line}\r\n# pass 4\r\n"
    assert _parse_node_test_summary_count(output) == 4


def test_parse_node_test_summary_count_finds_summary_after_utf8_bom_on_first_tap_line():
    """npm on Windows may BOM-prefix the whole stdout — only the summary line may carry (?:\\ufeff)?."""
    output = "\ufeffTAP version 13\nok 1 - x\n# tests 4\n"
    assert _parse_node_test_summary_count(output) == 4


@pytest.mark.parametrize(
    "output",
    [
        "# TESTS 4\n",
        "ℹ TESTS 4\n",
    ],
)
def test_parse_node_test_summary_count_rejects_uppercase_tests_label(output: str):
    """Summary label is lowercase `tests` — TAP `# pass` noise must not satisfy a case-folded match."""
    assert _parse_node_test_summary_count(output) is None


@pytest.mark.parametrize(
    "output",
    [
        "  # tests 4\n",
        "\tℹ tests 4\n",
        "# tests\n",
        "# tests four\n",
        "# tests 4 extra\n",
        "# tests  4\n",
        "# Tests 4\n",
        "# tests 04\n",
        "# tests 007\n",
        "ℹ tests 04\n",
        "# tests 4.0\n",
        "# pass 4\n",
        "# fail 0\n",
        "# tests\t4\n",
        "# test 4\n",
        "ℹ test 4\n",
        "ℹ pass 4\n",
        "ℹ suites 4\n",
        "# suites 4\n",
        "\ufeff# tests 04\n",
    ],
)
def test_parse_node_test_summary_count_rejects_malformed_summary_lines(output: str):
    """Summary must be a line-start `# tests N` / `ℹ tests N` — partial or indented lines are ignored."""
    assert _parse_node_test_summary_count(output) is None


def test_parse_node_test_summary_count_uses_first_summary_line():
    output = "# tests 9\n# tests 4\nℹ tests 7\n"
    assert _parse_node_test_summary_count(output) == 9


def test_parse_node_test_summary_count_finds_info_summary_among_sibling_metric_lines():
    """Node 24+ emits ℹ suites/pass/fail siblings — only the `ℹ tests N` line is the harness total."""
    output = "\n".join(
        (
            "TAP version 13",
            "ok 1 - issue form YAML files parse and match GitHub form structure",
            "ℹ tests 4",
            "ℹ suites 0",
            "ℹ pass 4",
            "ℹ fail 0",
            "ℹ cancelled 0",
            "ℹ skipped 0",
            "ℹ todo 0",
            "ℹ duration_ms 96.270205",
        )
    )
    assert _parse_node_test_summary_count(output) == 4


@pytest.mark.parametrize(
    "summary_line",
    ["# tests 4", "ℹ tests 4"],
)
def test_parse_node_test_summary_count_finds_summary_after_tap_output(summary_line: str):
    """CI harness parses npm stdout, not isolated summary lines — TAP lines must not break the match."""
    output = "\n".join(
        (
            "TAP version 13",
            "# Subtest: issue form YAML files parse and match GitHub form structure",
            "ok 1 - issue form YAML files parse and match GitHub form structure",
            "1..2",
            summary_line,
            "# pass 4",
            "# fail 0",
        )
    )
    assert _parse_node_test_summary_count(output) == 4


@pytest.mark.parametrize(
    "summary_line",
    ["# tests 4", "ℹ tests 4"],
)
def test_parse_node_test_summary_count_accepts_summary_without_trailing_newline(summary_line: str):
    """npm may not terminate stdout with a newline — the MULTILINE anchor must still match the last line."""
    assert _parse_node_test_summary_count(summary_line) == 4


@pytest.mark.parametrize(
    "summary_line",
    ["# tests 4", "ℹ tests 4"],
)
def test_parse_node_test_summary_count_finds_summary_in_tap_stdout_without_trailing_newline(summary_line: str):
    """Full npm stdout buffers often omit the final newline — the first summary line must still parse."""
    output = "\n".join(
        (
            "TAP version 13",
            "# Subtest: issue form YAML files parse and match GitHub form structure",
            "ok 1 - issue form YAML files parse and match GitHub form structure",
            "1..2",
            summary_line,
            "# pass 4",
            "# fail 0",
        )
    )
    assert _parse_node_test_summary_count(output) == 4


@pytest.mark.parametrize(
    "output",
    [
        "#\ufeff tests 4\n",
        "ℹ\ufeff tests 4\n",
        "TAP version 13\n#\ufeff tests 4\n",
    ],
)
def test_parse_node_test_summary_count_rejects_utf8_bom_between_prefix_and_label(output: str):
    """BOM must sit only before `#` / `ℹ` — mid-line BOM is TAP noise and must not yield a false pass count."""
    assert _parse_node_test_summary_count(output) is None


def test_issue_forms_node_harness_reports_expected_test_count():
    """Issue-form CI only runs npm test — deleted Node cases can slip through while pytest stays green."""
    subprocess.run(
        ["npm", "ci"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    result = subprocess.run(
        ["npm", "test"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    count = _parse_node_test_summary_count(result.stdout)
    assert count is not None, f"could not parse node --test summary: {result.stdout!r}"
    assert count == EXPECTED_NODE_TEST_COUNT


def test_validation_suite_collects_expected_test_count():
    """Accidental test deletion can leave modules in place — collection count is the backstop."""
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    match = re.search(r"(\d+) tests collected", result.stdout)
    assert match, f"could not parse pytest collection output: {result.stdout!r}"
    assert int(match.group(1)) == EXPECTED_VALIDATION_TEST_COUNT


def test_tests_directory_has_no_non_python_artifacts():
    """Accidental fixtures or config files in tests/ can change pytest collection behavior."""
    tests_dir = REPO_ROOT / "tests"
    non_python = sorted(
        path.name
        for path in tests_dir.iterdir()
        if path.name != "__pycache__" and path.suffix != ".py"
    )

    assert non_python == []


def test_requirements_dev_lists_only_test_dependencies():
    requirements = (REPO_ROOT / "requirements-dev.txt").read_text(encoding="utf-8").splitlines()
    non_empty = [line for line in requirements if line.strip() and not line.strip().startswith("#")]

    assert non_empty == ["pytest>=8.0,<9", "PyYAML>=6.0,<7"]


def test_validate_workflow_push_trigger_limited_to_main():
    """Push validation should gate main merges, not every branch push."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    triggers = _workflow_triggers(workflow)

    push_trigger = triggers.get("push", {})
    assert push_trigger.get("branches") == ["main"]
    assert "tags" not in push_trigger
    assert "paths" not in push_trigger


def test_validate_workflow_has_only_pull_request_and_push_triggers():
    """Extra triggers (schedule, workflow_dispatch) add CI cost and drift risk."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    triggers = _workflow_triggers(workflow)

    assert set(triggers.keys()) == {"pull_request", "push"}


def test_validate_workflow_omits_elevated_permissions():
    """Validation needs only checkout + pytest — avoid broad GITHUB_TOKEN scopes."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))

    permissions = workflow.get("permissions")
    assert permissions is None or permissions == {"contents": "read"}


def test_validate_workflow_omits_secrets_and_environment_variables():
    """Org profile CI must not depend on repo secrets or injected env vars."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))

    assert "env" not in workflow
    assert "secrets" not in workflow

    for step in workflow["jobs"]["test"]["steps"]:
        assert "env" not in step or step["env"] == {}
        run_command = step.get("run", "")
        assert "${{ secrets." not in run_command


def test_validate_workflow_omits_concurrency_block():
    """Concurrency settings can cancel in-flight validation runs and hide regressions."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))

    assert "concurrency" not in workflow


def test_validate_workflow_job_has_no_strategy_matrix():
    """Single validation path keeps pytest deterministic and CI fast."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    test_job = workflow["jobs"]["test"]

    assert "strategy" not in test_job


def test_validate_workflow_job_has_no_needs_dependencies():
    """Validation must not depend on other jobs — org profile has one CI gate."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    test_job = workflow["jobs"]["test"]

    assert "needs" not in test_job


def test_validate_workflow_steps_do_not_use_continue_on_error():
    """Failed pytest must fail the workflow — continue-on-error hides regressions."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))

    for step in workflow["jobs"]["test"]["steps"]:
        assert step.get("continue-on-error") is not True


def test_validate_workflow_omits_job_timeout_minutes():
    """Arbitrary job timeouts can flake on slow CI runners and hide real regressions."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    test_job = workflow["jobs"]["test"]

    assert "timeout-minutes" not in test_job


def test_validate_workflow_steps_omit_timeout_minutes():
    """Step-level timeouts can abort pytest mid-run and produce misleading green builds."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))

    for step in workflow["jobs"]["test"]["steps"]:
        assert "timeout-minutes" not in step


def test_validate_workflow_omits_defaults_run_shell_override():
    """Explicit shell overrides can drift from ubuntu-latest defaults and break pip/pytest paths."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))

    defaults = workflow.get("defaults", {})
    run_defaults = defaults.get("run", {})

    assert "shell" not in run_defaults


def test_validate_workflow_steps_omit_working_directory():
    """Steps must run from repo root — working-directory overrides break relative test paths."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))

    for step in workflow["jobs"]["test"]["steps"]:
        assert "working-directory" not in step


def test_validate_workflow_steps_omit_conditional_execution():
    """Conditional steps can skip pytest on certain events and hide profile regressions."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))

    for step in workflow["jobs"]["test"]["steps"]:
        assert "if" not in step


def test_validate_workflow_has_exactly_four_steps():
    """Partial reverts can drop install or pytest steps while leaving checkout/setup intact."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))

    assert len(workflow["jobs"]["test"]["steps"]) == 4


def test_validate_workflow_checkout_omits_with_overrides():
    """Checkout overrides can cause shallow clones or credential persistence drift."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    checkout = next(
        step for step in workflow["jobs"]["test"]["steps"]
        if step.get("uses", "").startswith("actions/checkout")
    )

    assert "with" not in checkout


def test_validate_workflow_uses_only_checkout_and_setup_python_actions():
    """Only pinned GitHub Actions should run — third-party actions add supply-chain risk."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    action_steps = [
        step["uses"]
        for step in workflow["jobs"]["test"]["steps"]
        if "uses" in step
    ]

    assert action_steps == ["actions/checkout@v4", "actions/setup-python@v5"]


def test_validate_workflow_pytest_runs_full_suite_without_path_filters():
    """Narrowing pytest scope silently drops entire test modules while CI stays green."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    pytest_step = next(
        step for step in workflow["jobs"]["test"]["steps"]
        if step.get("name") == "Run validation tests"
    )

    run_command = pytest_step["run"].strip()
    assert run_command == "pytest -q"
    assert "tests/" not in run_command
    assert "-k" not in run_command
    assert "--ignore" not in run_command


def test_validate_workflow_omits_job_level_permissions():
    """Job-level permissions can override workflow scopes and widen GITHUB_TOKEN access."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    test_job = workflow["jobs"]["test"]

    assert "permissions" not in test_job


def test_validate_workflow_actions_pin_major_version_only():
    """Minor/patch action pins (@v4.2.2) drift silently when upstream releases change."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    action_steps = [
        step["uses"]
        for step in workflow["jobs"]["test"]["steps"]
        if step.get("uses", "").startswith("actions/")
    ]

    for action_ref in action_steps:
        assert re.fullmatch(r"actions/[\w-]+@v\d+", action_ref), action_ref
        assert "." not in action_ref.split("@", 1)[1]


def test_validate_workflow_setup_python_with_has_only_required_keys():
    """Extra setup-python keys (check-latest, architecture) can change CI behavior unexpectedly."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    setup_python = next(
        step for step in workflow["jobs"]["test"]["steps"]
        if step.get("uses", "").startswith("actions/setup-python")
    )

    assert set(setup_python["with"].keys()) == {
        "python-version",
        "cache",
        "cache-dependency-path",
    }
    assert setup_python["with"]["python-version"] == "3.12"
    assert setup_python["with"]["cache"] == "pip"


def test_validate_workflow_test_job_has_only_expected_keys():
    """Job-level container/services/env keys can change CI behavior while pytest still appears to run."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))

    assert set(workflow["jobs"]["test"].keys()) == {"runs-on", "steps"}


CANONICAL_VALIDATE_WORKFLOW = """\
name: Validate org profile

on:
  pull_request:
  push:
    branches:
      - main

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: pip
          cache-dependency-path: requirements-dev.txt

      - name: Install test dependencies
        run: pip install -r requirements-dev.txt

      - name: Run validation tests
        run: pytest -q
"""


def test_validate_workflow_matches_canonical_document():
    """Raw-file backstop catches trigger key casing, step order, and pip/pytest command drift."""
    workflow_text = WORKFLOW_PATH.read_text(encoding="utf-8")
    assert workflow_text == CANONICAL_VALIDATE_WORKFLOW


def test_issue_forms_workflow_runs_on_pull_request_and_main_push():
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))
    triggers = _workflow_triggers(workflow)

    assert "pull_request" in triggers
    assert triggers["push"]["branches"] == ["main"]


def test_issue_forms_workflow_executes_npm_test():
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))
    test_job = workflow["jobs"]["test"]

    run_commands = [step.get("run", "") for step in test_job["steps"] if "run" in step]
    step_names = [step.get("name", "") for step in test_job["steps"]]

    assert any(command.strip() == "npm ci" for command in run_commands)
    assert any(command.strip() == "npm test" for command in run_commands)
    assert "Install dependencies" in step_names
    assert "Run tests" in step_names


def test_issue_forms_workflow_pins_node_version_and_npm_cache():
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))
    setup_node = next(
        step for step in workflow["jobs"]["test"]["steps"] if step.get("uses", "").startswith("actions/setup-node")
    )

    assert setup_node["uses"] == "actions/setup-node@v4"
    assert setup_node["with"]["node-version"] == "22"
    assert setup_node["with"]["cache"] == "npm"


def test_issue_forms_workflow_has_exactly_four_steps():
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))

    assert len(workflow["jobs"]["test"]["steps"]) == 4


def test_issue_forms_workflow_uses_checkout_setup_node_and_npm_commands():
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))
    action_steps = [
        step["uses"]
        for step in workflow["jobs"]["test"]["steps"]
        if step.get("uses", "").startswith("actions/")
    ]

    assert action_steps == ["actions/checkout@v4", "actions/setup-node@v4"]


def test_package_json_runs_node_test_harness_for_issue_forms():
    package = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))

    assert package.get("scripts", {}).get("test") == "node --test"
    assert "yaml" in package.get("devDependencies", {})


CANONICAL_PACKAGE_JSON = """{
  "name": "@monstergaming/dot-github",
  "private": true,
  "description": "Monster Gaming org profile and shared GitHub configuration",
  "license": "Apache-2.0",
  "scripts": {
    "test": "node --test"
  },
  "devDependencies": {
    "yaml": "^2.6.1"
  }
}
"""


def test_package_json_matches_canonical_document():
    """Full-document guard for npm CI — script or yaml pin drift slips past JSON field checks."""
    package_text = (REPO_ROOT / "package.json").read_text(encoding="utf-8")
    assert package_text == CANONICAL_PACKAGE_JSON


CANONICAL_PACKAGE_LOCK_JSON = """{
  "name": "@monstergaming/dot-github",
  "lockfileVersion": 3,
  "requires": true,
  "packages": {
    "": {
      "name": "@monstergaming/dot-github",
      "license": "Apache-2.0",
      "devDependencies": {
        "yaml": "^2.6.1"
      }
    },
    "node_modules/yaml": {
      "version": "2.9.1",
      "resolved": "https://registry.npmjs.org/yaml/-/yaml-2.9.1.tgz",
      "integrity": "sha512-3NxN8+78OdzbT7C/WjGsyfPAtJaN3FNDsWxv7Y7mcDsT/oOmgW8BpyQQFFBnvZE3j9Y2Sdz1ULFLezL7Eb2yFw==",
      "dev": true,
      "license": "ISC",
      "bin": {
        "yaml": "bin.mjs"
      },
      "engines": {
        "node": ">= 14.6"
      },
      "funding": {
        "url": "https://github.com/sponsors/eemeli"
      }
    }
  }
}
"""


def test_package_lock_matches_canonical_document():
    """Full-document guard for npm ci — unpinned yaml resolution breaks issue-form validation in CI."""
    lock_text = (REPO_ROOT / "package-lock.json").read_text(encoding="utf-8")
    assert lock_text == CANONICAL_PACKAGE_LOCK_JSON


def test_issue_forms_node_test_module_exists():
    node_test = REPO_ROOT / "test" / "issue-templates.test.mjs"
    assert node_test.is_file()
    text = node_test.read_text(encoding="utf-8")
    assert "SUPPORTED_BODY_TYPES" in text
    assert "parseYaml" in text


def test_issue_forms_node_test_validates_bug_report_placeholder_against_ci_pins():
    """Issue-form CI runs only npm test — placeholder/pin drift must fail there, not only under pytest."""
    node_test = REPO_ROOT / "test" / "issue-templates.test.mjs"
    text = node_test.read_text(encoding="utf-8")
    assert "validate.yml" in text
    assert "validate-issue-forms.yml" in text
    assert "bug report environment placeholder tracks both CI workflow pins" in text


def test_issue_templates_py_hardcoded_environment_placeholder_matches_workflow_pins():
    """Hardcoded backstop in test_issue_templates.py must track CI pins — derived-only updates miss the literal guard."""
    pytest_workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    setup_python = next(
        step
        for step in pytest_workflow["jobs"]["test"]["steps"]
        if step.get("uses", "").startswith("actions/setup-python")
    )
    python_version = setup_python["with"]["python-version"]

    issue_forms_workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))
    setup_node = next(
        step
        for step in issue_forms_workflow["jobs"]["test"]["steps"]
        if step.get("uses", "").startswith("actions/setup-node")
    )
    node_version = setup_node["with"]["node-version"]

    expected_placeholder = f"e.g., Node {node_version}, Python {python_version}, Rust 1.95"
    issue_templates_test = (REPO_ROOT / "tests" / "test_issue_templates.py").read_text(
        encoding="utf-8"
    )
    match = re.search(
        r'environment\["attributes"\]\["placeholder"\] == "([^"]+)"',
        issue_templates_test,
    )
    assert match, "test_issue_templates.py must hardcode bug report environment placeholder for CI pin backstop"
    assert match.group(1) == expected_placeholder


CANONICAL_VALIDATE_ISSUE_FORMS_WORKFLOW = """\
# Copyright 2026 Monster Gaming
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

name: Validate issue forms

on:
  push:
    branches: [main]
  pull_request:

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: "22"
          cache: npm
      - name: Install dependencies
        run: npm ci
      - name: Run tests
        run: npm test
"""


def test_issue_forms_workflow_matches_canonical_document():
    """Raw-file backstop for Node issue-form CI — npm test omission slips past PyYAML substring checks."""
    workflow_text = ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8")
    assert workflow_text == CANONICAL_VALIDATE_ISSUE_FORMS_WORKFLOW


def test_issue_forms_workflow_has_only_pull_request_and_push_triggers():
    """Extra triggers (schedule, workflow_dispatch) add CI cost and drift risk."""
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))
    triggers = _workflow_triggers(workflow)

    assert set(triggers.keys()) == {"pull_request", "push"}


def test_issue_forms_workflow_pull_request_triggers_on_all_branches():
    """PR validation must run on every branch, not only main-targeting PRs."""
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))
    triggers = _workflow_triggers(workflow)

    pull_request_trigger = triggers["pull_request"]
    assert pull_request_trigger is None or pull_request_trigger == {}


def test_issue_forms_workflow_push_trigger_limited_to_main():
    """Push validation should gate main merges, not every branch push."""
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))
    triggers = _workflow_triggers(workflow)

    push_trigger = triggers.get("push", {})
    assert push_trigger.get("branches") == ["main"]
    assert "tags" not in push_trigger
    assert "paths" not in push_trigger


def test_issue_forms_workflow_omits_secrets_and_environment_variables():
    """Issue-form CI must not depend on repo secrets or injected env vars."""
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))

    assert "env" not in workflow
    assert "secrets" not in workflow

    for step in workflow["jobs"]["test"]["steps"]:
        assert "env" not in step or step["env"] == {}
        run_command = step.get("run", "")
        assert "${{ secrets." not in run_command


def test_issue_forms_workflow_omits_elevated_permissions():
    """Validation needs only checkout + npm test — avoid broad GITHUB_TOKEN scopes."""
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))

    permissions = workflow.get("permissions")
    assert permissions is None or permissions == {"contents": "read"}


def test_issue_forms_workflow_steps_do_not_use_continue_on_error():
    """Failed npm test must fail the workflow — continue-on-error hides form regressions."""
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))

    for step in workflow["jobs"]["test"]["steps"]:
        assert step.get("continue-on-error") is not True


def test_issue_forms_workflow_steps_omit_conditional_execution():
    """Conditional steps can skip npm test on certain events and hide template regressions."""
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))

    for step in workflow["jobs"]["test"]["steps"]:
        assert "if" not in step


def test_issue_forms_workflow_omits_concurrency_block():
    """Concurrency settings can cancel in-flight validation runs and hide regressions."""
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))

    assert "concurrency" not in workflow


def test_issue_forms_workflow_test_job_has_only_expected_keys():
    """Job-level container/services/env keys can change CI behavior while npm test still appears to run."""
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))

    assert set(workflow["jobs"]["test"].keys()) == {"runs-on", "steps"}


def test_issue_forms_workflow_actions_pin_major_version_only():
    """Minor/patch action pins drift silently when upstream releases change."""
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))
    action_steps = [
        step["uses"]
        for step in workflow["jobs"]["test"]["steps"]
        if step.get("uses", "").startswith("actions/")
    ]

    for action_ref in action_steps:
        assert re.fullmatch(r"actions/[\w-]+@v\d+", action_ref), action_ref
        assert "." not in action_ref.split("@", 1)[1]


def test_issue_forms_workflow_checkout_omits_with_overrides():
    """Checkout overrides can cause shallow clones or credential persistence drift."""
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))
    checkout = next(
        step for step in workflow["jobs"]["test"]["steps"]
        if step.get("uses", "").startswith("actions/checkout")
    )

    assert "with" not in checkout


def test_issue_forms_workflow_steps_omit_working_directory():
    """Steps must run from repo root — working-directory overrides break npm test paths."""
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))

    for step in workflow["jobs"]["test"]["steps"]:
        assert "working-directory" not in step


def test_issue_forms_workflow_npm_test_runs_full_harness_without_filters():
    """Narrowing node --test scope silently drops issue-template checks while CI stays green."""
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))
    npm_step = next(
        step for step in workflow["jobs"]["test"]["steps"]
        if step.get("name") == "Run tests"
    )

    run_command = npm_step["run"].strip()
    assert run_command == "npm test"
    assert "--test-name-pattern" not in run_command
    assert "test/" not in run_command


def test_both_validation_workflows_share_identical_event_triggers():
    """Profile and issue-form gates must fire on the same events — split triggers hide regressions."""
    pytest_workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    issue_forms_workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))

    assert _workflow_triggers(pytest_workflow) == _workflow_triggers(issue_forms_workflow)
