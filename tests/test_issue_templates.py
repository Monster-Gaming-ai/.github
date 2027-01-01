"""Validate GitHub issue form templates added in LUX-1271."""

from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "validate.yml"
ISSUE_FORMS_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "validate-issue-forms.yml"
ISSUE_TEMPLATE_DIR = REPO_ROOT / ".github" / "ISSUE_TEMPLATE"

TEMPLATE_FILES = {
    "bug_report.yml": {
        "name": "Bug Report",
        "description": "Report a bug in this SDK",
        "labels": ["bug"],
        "required_field_ids": {"description", "reproduction"},
    },
    "feature_request.yml": {
        "name": "Feature Request",
        "description": "Suggest a new feature or improvement",
        "labels": ["enhancement"],
        "required_field_ids": {"problem", "solution"},
    },
}


def _load_template(filename: str) -> dict:
    path = ISSUE_TEMPLATE_DIR / filename
    assert path.is_file(), f"missing issue template: {path}"
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


@pytest.mark.parametrize("filename,expectations", TEMPLATE_FILES.items())
def test_issue_template_is_valid_github_form(filename, expectations):
    template = _load_template(filename)

    assert template.get("name") == expectations["name"]
    assert template.get("description") == expectations["description"]
    assert template.get("labels") == expectations["labels"]

    body = template.get("body")
    assert isinstance(body, list) and body, "issue form body must be a non-empty list"

    field_ids = set()
    for field in body:
        assert isinstance(field, dict)
        assert field.get("type") in {
            "textarea",
            "input",
            "dropdown",
            "checkboxes",
            "markdown",
        }
        field_id = field.get("id")
        assert isinstance(field_id, str) and field_id.strip()
        field_ids.add(field_id)

        attributes = field.get("attributes")
        assert isinstance(attributes, dict)
        assert isinstance(attributes.get("label"), str) and attributes["label"].strip()

    missing_required = expectations["required_field_ids"] - field_ids
    assert not missing_required, f"missing required fields: {sorted(missing_required)}"


@pytest.mark.parametrize("filename,expectations", TEMPLATE_FILES.items())
def test_issue_template_marks_critical_fields_required(filename, expectations):
    template = _load_template(filename)
    required_ids = expectations["required_field_ids"]

    validated_ids = {
        field["id"]
        for field in template["body"]
        if field.get("validations", {}).get("required") is True
    }

    missing = required_ids - validated_ids
    assert not missing, f"fields must be marked required: {sorted(missing)}"


def test_bug_report_template_targets_reproduction_workflow():
    template = _load_template("bug_report.yml")
    fields_by_id = {field["id"]: field for field in template["body"]}

    assert "version" in fields_by_id
    assert "environment" in fields_by_id
    assert fields_by_id["version"]["type"] == "input"
    assert fields_by_id["environment"]["type"] == "input"


@pytest.mark.parametrize("filename", TEMPLATE_FILES.keys())
def test_issue_template_field_ids_are_unique(filename):
    template = _load_template(filename)
    field_ids = [field["id"] for field in template["body"]]

    duplicates = sorted({field_id for field_id in field_ids if field_ids.count(field_id) > 1})
    assert not duplicates, f"duplicate field ids break GitHub forms: {duplicates}"


def test_issue_template_directory_has_expected_templates():
    present = {path.name for path in ISSUE_TEMPLATE_DIR.glob("*.yml")}
    assert present == set(TEMPLATE_FILES.keys())


def test_bug_report_includes_expected_behavior_field_for_triage():
    template = _load_template("bug_report.yml")
    fields_by_id = {field["id"]: field for field in template["body"]}

    expected_field = fields_by_id["expected"]
    assert expected_field["type"] == "textarea"
    assert expected_field.get("validations", {}).get("required") is not True


def test_feature_request_includes_alternatives_field():
    template = _load_template("feature_request.yml")
    fields_by_id = {field["id"]: field for field in template["body"]}

    alternatives = fields_by_id["alternatives"]
    assert alternatives["type"] == "textarea"
    assert alternatives.get("validations", {}).get("required") is not True


@pytest.mark.parametrize(
    "filename,field_id,placeholder_fragment",
    [
        ("bug_report.yml", "version", "0.0.5"),
        ("bug_report.yml", "environment", "Python 3.12"),
    ],
)
def test_bug_report_placeholders_guide_reporters(filename, field_id, placeholder_fragment):
    template = _load_template(filename)
    fields_by_id = {field["id"]: field for field in template["body"]}

    placeholder = fields_by_id[field_id]["attributes"].get("placeholder", "")
    assert placeholder_fragment in placeholder


def test_bug_report_required_fields_include_reporter_guidance():
    template = _load_template("bug_report.yml")
    fields_by_id = {field["id"]: field for field in template["body"]}

    description = fields_by_id["description"]["attributes"]
    reproduction = fields_by_id["reproduction"]["attributes"]

    assert "bug" in description["description"].lower()
    assert "reproduce" in reproduction["description"].lower()


def test_bug_report_description_field_has_exact_guidance_text():
    template = _load_template("bug_report.yml")
    description = next(field for field in template["body"] if field["id"] == "description")

    assert description["attributes"]["description"] == "A clear description of what the bug is."


def test_bug_report_reproduction_field_has_exact_guidance_text():
    template = _load_template("bug_report.yml")
    reproduction = next(field for field in template["body"] if field["id"] == "reproduction")

    assert reproduction["attributes"]["description"] == "How can we reproduce the behavior?"


def test_feature_request_problem_field_targets_user_need():
    template = _load_template("feature_request.yml")
    problem = next(field for field in template["body"] if field["id"] == "problem")

    assert "problem" in problem["attributes"]["label"].lower()
    assert "problem" in problem["attributes"]["description"].lower()


def test_feature_request_solution_field_is_required_with_guidance():
    template = _load_template("feature_request.yml")
    solution = next(field for field in template["body"] if field["id"] == "solution")

    assert solution.get("validations", {}).get("required") is True
    assert "solution" in solution["attributes"]["label"].lower()
    assert "work" in solution["attributes"]["description"].lower()


def test_bug_report_fields_follow_triage_order():
    template = _load_template("bug_report.yml")
    field_ids = [field["id"] for field in template["body"]]

    assert field_ids == ["description", "reproduction", "expected", "version", "environment"]


def test_feature_request_fields_follow_problem_solution_order():
    template = _load_template("feature_request.yml")
    field_ids = [field["id"] for field in template["body"]]

    problem_idx = field_ids.index("problem")
    solution_idx = field_ids.index("solution")
    alternatives_idx = field_ids.index("alternatives")

    assert problem_idx < solution_idx
    assert solution_idx < alternatives_idx


def test_feature_request_fields_follow_exact_order():
    """GitHub forms render fields in list order; reordering breaks contributor workflow."""
    template = _load_template("feature_request.yml")
    field_ids = [field["id"] for field in template["body"]]

    assert field_ids == ["problem", "solution", "alternatives"]


def test_bug_report_template_has_exactly_five_fields():
    template = _load_template("bug_report.yml")
    assert len(template["body"]) == 5


def test_feature_request_template_has_exactly_three_fields():
    template = _load_template("feature_request.yml")
    assert len(template["body"]) == 3


def test_bug_report_expected_field_guides_triage_without_blocking_submit():
    template = _load_template("bug_report.yml")
    expected = next(field for field in template["body"] if field["id"] == "expected")

    assert expected["type"] == "textarea"
    assert "expect" in expected["attributes"]["description"].lower()
    assert expected.get("validations", {}).get("required") is not True


def test_feature_request_alternatives_field_guides_contributors():
    template = _load_template("feature_request.yml")
    alternatives = next(field for field in template["body"] if field["id"] == "alternatives")

    assert alternatives["type"] == "textarea"
    assert "alternative" in alternatives["attributes"]["label"].lower()
    assert "approach" in alternatives["attributes"]["description"].lower()
    assert alternatives.get("validations", {}).get("required") is not True


def test_bug_report_metadata_fields_are_optional():
    template = _load_template("bug_report.yml")
    fields_by_id = {field["id"]: field for field in template["body"]}

    for field_id in ("expected", "version", "environment"):
        field = fields_by_id[field_id]
        assert field.get("validations", {}).get("required") is not True


def test_bug_report_template_scopes_issues_to_sdk():
    template = _load_template("bug_report.yml")

    assert "SDK" in template["description"]


def test_bug_report_environment_placeholder_covers_all_official_sdks():
    template = _load_template("bug_report.yml")
    environment = next(field for field in template["body"] if field["id"] == "environment")
    placeholder = environment["attributes"].get("placeholder", "")

    for runtime_hint in ("Node 22", "Python 3.12", "Rust 1.95"):
        assert runtime_hint in placeholder


def test_bug_report_environment_placeholder_matches_profile_sdk_languages():
    """Bug triage hints must stay aligned with the three SDKs advertised on the org profile."""
    profile = (REPO_ROOT / "profile" / "README.md").read_text(encoding="utf-8")
    sdk_section = profile.split("## Official SDKs", maxsplit=1)[1].split("## Links", maxsplit=1)[0]

    template = _load_template("bug_report.yml")
    environment = next(field for field in template["body"] if field["id"] == "environment")
    placeholder = environment["attributes"].get("placeholder", "")

    sdk_runtime_pairs = (
        ("TypeScript / JavaScript", "Node"),
        ("Python", "Python"),
        ("Rust", "Rust"),
    )
    for language, runtime in sdk_runtime_pairs:
        assert language in sdk_section, f"org profile must document {language} SDK"
        assert runtime in placeholder, (
            f"bug report environment placeholder must reference {runtime} for {language} reporters"
        )


def test_bug_report_environment_placeholder_runtime_order_matches_sdk_table():
    """Runtime hints must follow SDK table order — reordering breaks reporter expectations."""
    profile = (REPO_ROOT / "profile" / "README.md").read_text(encoding="utf-8")
    sdk_section = profile.split("## Official SDKs", maxsplit=1)[1].split("## Links", maxsplit=1)[0]
    sdk_rows = [
        line
        for line in sdk_section.splitlines()
        if line.startswith("|") and "Language" not in line and "---" not in line
    ]
    sdk_languages = [row.split("|", maxsplit=3)[1].strip() for row in sdk_rows]

    template = _load_template("bug_report.yml")
    environment = next(field for field in template["body"] if field["id"] == "environment")
    placeholder = environment["attributes"].get("placeholder", "")

    runtime_by_language = {
        "TypeScript / JavaScript": "Node",
        "Python": "Python",
        "Rust": "Rust",
    }
    expected_runtimes = [runtime_by_language[language] for language in sdk_languages]
    placeholder_runtimes = [runtime for runtime in expected_runtimes if runtime in placeholder]

    assert placeholder_runtimes == expected_runtimes
    assert placeholder.index(placeholder_runtimes[0]) < placeholder.index(placeholder_runtimes[1])
    assert placeholder.index(placeholder_runtimes[1]) < placeholder.index(placeholder_runtimes[2])


def test_bug_report_environment_python_version_matches_ci_workflow():
    """Bug triage Python hint must match the CI validation Python pin."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    setup_python = next(
        step
        for step in workflow["jobs"]["test"]["steps"]
        if step.get("uses", "").startswith("actions/setup-python")
    )
    python_version = setup_python["with"]["python-version"]

    template = _load_template("bug_report.yml")
    environment = next(field for field in template["body"] if field["id"] == "environment")
    placeholder = environment["attributes"].get("placeholder", "")

    assert f"Python {python_version}" in placeholder


def test_bug_report_environment_node_version_matches_issue_forms_ci_workflow():
    """Bug triage Node hint must match the issue-form validation Node pin — Python cross-check alone misses JS reporters."""
    workflow = yaml.safe_load(ISSUE_FORMS_WORKFLOW_PATH.read_text(encoding="utf-8"))
    setup_node = next(
        step
        for step in workflow["jobs"]["test"]["steps"]
        if step.get("uses", "").startswith("actions/setup-node")
    )
    node_version = setup_node["with"]["node-version"]

    template = _load_template("bug_report.yml")
    environment = next(field for field in template["body"] if field["id"] == "environment")
    placeholder = environment["attributes"].get("placeholder", "")

    assert f"Node {node_version}" in placeholder


def test_bug_report_environment_placeholder_matches_both_ci_workflow_pins():
    """Single derived placeholder must track both pytest and issue-form CI pins — substring checks can pass while the exact hint drifts."""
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

    template = _load_template("bug_report.yml")
    environment = next(field for field in template["body"] if field["id"] == "environment")
    placeholder = environment["attributes"].get("placeholder", "")

    assert (
        placeholder
        == f"e.g., Node {node_version}, Python {python_version}, Rust 1.95"
    )


def test_bug_report_template_metadata():
    template = _load_template("bug_report.yml")

    assert template["name"] == "Bug Report"
    assert template["description"] == "Report a bug in this SDK"
    assert template["labels"] == ["bug"]


def test_feature_request_template_metadata():
    template = _load_template("feature_request.yml")

    assert template["name"] == "Feature Request"
    assert template["description"] == "Suggest a new feature or improvement"
    assert template["labels"] == ["enhancement"]


def test_bug_report_and_feature_request_labels_are_distinct():
    """Bug and enhancement labels must not overlap — shared labels break triage automation."""
    bug = _load_template("bug_report.yml")
    feature = _load_template("feature_request.yml")

    bug_labels = set(bug["labels"])
    feature_labels = set(feature["labels"])

    assert bug_labels.isdisjoint(feature_labels)
    assert bug_labels == {"bug"}
    assert feature_labels == {"enhancement"}


def test_bug_report_required_fields_are_textareas():
    template = _load_template("bug_report.yml")
    fields_by_id = {field["id"]: field for field in template["body"]}

    for field_id in ("description", "reproduction"):
        field = fields_by_id[field_id]
        assert field["type"] == "textarea"
        assert field.get("validations", {}).get("required") is True


def test_feature_request_fields_are_all_textareas():
    template = _load_template("feature_request.yml")

    for field in template["body"]:
        assert field["type"] == "textarea", f"feature request field {field['id']} must be textarea"


def test_bug_report_version_field_labels_sdk_scope():
    template = _load_template("bug_report.yml")
    version = next(field for field in template["body"] if field["id"] == "version")

    assert version["attributes"]["label"] == "SDK Version"
    assert "placeholder" in version["attributes"]


def test_bug_report_environment_field_label():
    template = _load_template("bug_report.yml")
    environment = next(field for field in template["body"] if field["id"] == "environment")

    assert environment["attributes"]["label"] == "Environment"
    assert environment["type"] == "input"


def test_bug_report_required_field_labels_guide_reporters():
    template = _load_template("bug_report.yml")
    fields_by_id = {field["id"]: field for field in template["body"]}

    assert fields_by_id["description"]["attributes"]["label"] == "Describe the bug"
    assert fields_by_id["reproduction"]["attributes"]["label"] == "Steps to reproduce"


def test_feature_request_proposed_solution_label():
    template = _load_template("feature_request.yml")
    solution = next(field for field in template["body"] if field["id"] == "solution")

    assert solution["attributes"]["label"] == "Proposed solution"
    assert solution["attributes"]["description"] == "How would you like this to work?"


def test_bug_report_expected_field_label():
    template = _load_template("bug_report.yml")
    expected = next(field for field in template["body"] if field["id"] == "expected")

    assert expected["attributes"]["label"] == "Expected behavior"
    assert expected["attributes"]["description"] == "What did you expect to happen?"


def test_feature_request_problem_field_label():
    template = _load_template("feature_request.yml")
    problem = next(field for field in template["body"] if field["id"] == "problem")

    assert problem["attributes"]["label"] == "Problem"
    assert problem["attributes"]["description"] == "What problem does this feature solve?"


def test_feature_request_alternatives_field_label():
    template = _load_template("feature_request.yml")
    alternatives = next(field for field in template["body"] if field["id"] == "alternatives")

    assert alternatives["attributes"]["label"] == "Alternatives considered"
    assert alternatives["attributes"]["description"] == "Any other approaches you've thought about?"


def test_bug_report_version_placeholder_is_exact_sdk_example():
    template = _load_template("bug_report.yml")
    version = next(field for field in template["body"] if field["id"] == "version")

    assert version["attributes"]["placeholder"] == "e.g., 0.0.5"


def test_bug_report_environment_placeholder_lists_all_official_runtimes():
    template = _load_template("bug_report.yml")
    environment = next(field for field in template["body"] if field["id"] == "environment")

    assert environment["attributes"]["placeholder"] == "e.g., Node 22, Python 3.12, Rust 1.95"


def test_bug_report_has_exactly_two_required_fields():
    """Only description and reproduction block submit — extra required fields hurt triage."""
    template = _load_template("bug_report.yml")
    required_count = sum(
        1 for field in template["body"] if field.get("validations", {}).get("required") is True
    )

    assert required_count == 2


def test_feature_request_has_exactly_two_required_fields():
    """Problem and solution are required; alternatives stay optional for lightweight requests."""
    template = _load_template("feature_request.yml")
    required_count = sum(
        1 for field in template["body"] if field.get("validations", {}).get("required") is True
    )

    assert required_count == 2


@pytest.mark.parametrize("filename", TEMPLATE_FILES.keys())
def test_issue_templates_use_only_input_and_textarea_fields(filename):
    """Markdown/dropdown fields add maintenance cost and can break GitHub form rendering."""
    template = _load_template(filename)

    for field in template["body"]:
        assert field["type"] in {"textarea", "input"}, (
            f"{filename} field {field['id']!r} must be textarea or input, not {field['type']!r}"
        )


def test_issue_template_directory_has_no_config_yml():
    """config.yml can enable blank issues or contact links that bypass structured triage."""
    config_path = ISSUE_TEMPLATE_DIR / "config.yml"
    template_files = sorted(path.name for path in ISSUE_TEMPLATE_DIR.glob("*.yml"))

    assert not config_path.exists(), "issue template config.yml must not override form-only triage"
    assert template_files == ["bug_report.yml", "feature_request.yml"]


@pytest.mark.parametrize("filename", TEMPLATE_FILES.keys())
def test_issue_templates_have_only_expected_top_level_keys(filename):
    """Extra top-level keys (assignees, contact_links) can change triage behavior silently."""
    template = _load_template(filename)

    assert set(template.keys()) == {"name", "description", "labels", "body"}


def test_issue_template_optional_fields_omit_validations_key():
    """Optional fields must omit validations entirely — explicit false differs from absent key."""
    bug_report = _load_template("bug_report.yml")
    bug_fields = {field["id"]: field for field in bug_report["body"]}

    for field_id in ("expected", "version", "environment"):
        assert "validations" not in bug_fields[field_id]

    feature_request = _load_template("feature_request.yml")
    alternatives = next(field for field in feature_request["body"] if field["id"] == "alternatives")

    assert "validations" not in alternatives


def test_issue_template_required_fields_include_validations_block():
    """Required fields must declare validations explicitly — missing block breaks GitHub form enforcement."""
    bug_report = _load_template("bug_report.yml")
    for field_id in ("description", "reproduction"):
        field = next(field for field in bug_report["body"] if field["id"] == field_id)
        assert field.get("validations", {}).get("required") is True

    feature_request = _load_template("feature_request.yml")
    for field_id in ("problem", "solution"):
        field = next(field for field in feature_request["body"] if field["id"] == field_id)
        assert field.get("validations", {}).get("required") is True


@pytest.mark.parametrize("filename", TEMPLATE_FILES.keys())
def test_issue_template_body_fields_have_only_expected_keys(filename):
    """Typos like validation: (singular) silently drop GitHub form enforcement."""
    template = _load_template(filename)

    for field in template["body"]:
        allowed = {"type", "id", "attributes"}
        if field.get("validations", {}).get("required") is True:
            allowed.add("validations")
        unexpected = set(field.keys()) - allowed
        assert not unexpected, f"unexpected keys on {field['id']}: {sorted(unexpected)}"


@pytest.mark.parametrize(
    "filename,required_ids",
    [
        ("bug_report.yml", {"description", "reproduction"}),
        ("feature_request.yml", {"problem", "solution"}),
    ],
)
def test_issue_template_required_validations_are_exact_shape(filename, required_ids):
    """Extra validation keys may be ignored or break GitHub issue form rendering."""
    template = _load_template(filename)

    for field in template["body"]:
        if field["id"] in required_ids:
            assert field["validations"] == {"required": True}


CANONICAL_BUG_REPORT_YAML = """\
name: Bug Report
description: Report a bug in this SDK
labels: ["bug"]
body:
  - type: textarea
    id: description
    attributes:
      label: Describe the bug
      description: A clear description of what the bug is.
    validations:
      required: true
  - type: textarea
    id: reproduction
    attributes:
      label: Steps to reproduce
      description: How can we reproduce the behavior?
    validations:
      required: true
  - type: textarea
    id: expected
    attributes:
      label: Expected behavior
      description: What did you expect to happen?
  - type: input
    id: version
    attributes:
      label: SDK Version
      placeholder: e.g., 0.0.5
  - type: input
    id: environment
    attributes:
      label: Environment
      placeholder: e.g., Node 22, Python 3.12, Rust 1.95
"""

CANONICAL_FEATURE_REQUEST_YAML = """\
name: Feature Request
description: Suggest a new feature or improvement
labels: ["enhancement"]
body:
  - type: textarea
    id: problem
    attributes:
      label: Problem
      description: What problem does this feature solve?
    validations:
      required: true
  - type: textarea
    id: solution
    attributes:
      label: Proposed solution
      description: How would you like this to work?
    validations:
      required: true
  - type: textarea
    id: alternatives
    attributes:
      label: Alternatives considered
      description: Any other approaches you've thought about?
"""


def test_bug_report_template_matches_canonical_yaml():
    """GitHub issue forms are whitespace-sensitive — holistic guard for SDK bug intake fields."""
    path = REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml"
    assert path.read_text(encoding="utf-8") == CANONICAL_BUG_REPORT_YAML


def test_feature_request_template_matches_canonical_yaml():
    """Holistic guard for enhancement form copy and required-field layout."""
    path = REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / "feature_request.yml"
    assert path.read_text(encoding="utf-8") == CANONICAL_FEATURE_REQUEST_YAML
