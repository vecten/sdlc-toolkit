import json
import subprocess
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest
from readiness.generators import GeneratedFile
from readiness.model import Platform
from readiness.sources import (
    CommandResult,
    GitHubCliFactsSource,
    GitLabCliFactsSource,
    GitRepoFiles,
    SourceError,
    SubprocessRunner,
    WorkingTreeWriter,
    hosted_repository_from_remote,
    hosting_facts_source,
    platform_from_remote,
)


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, timeout=30)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "test@example.invalid")
    git(tmp_path, "config", "user.name", "Test")
    (tmp_path / "pyproject.toml").write_text("[tool.ruff]\nline-length = 100\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("import logging\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "first")
    (tmp_path / "uncommitted.md").write_text("not in the ref\n")
    return tmp_path


def test_git_files_lists_the_paths_at_the_ref_only(repo: Path) -> None:
    files = GitRepoFiles(repo, "HEAD", SubprocessRunner())
    assert list(files.paths()) == ["pyproject.toml", "src/app.py"]


def test_git_grep_returns_the_matching_paths_among_those_given(repo: Path) -> None:
    files = GitRepoFiles(repo, "HEAD", SubprocessRunner())
    assert files.grep(r"^\[tool\.ruff", ["pyproject.toml", "src/app.py"], False) == {
        "pyproject.toml"
    }
    assert files.grep("IMPORT LOGGING", ["src/app.py"], True) == {"src/app.py"}
    assert files.grep("structlog", ["src/app.py"], False) == frozenset()


def test_git_grep_of_no_paths_matches_nothing(repo: Path) -> None:
    assert GitRepoFiles(repo, "HEAD", SubprocessRunner()).grep("x", [], False) == frozenset()


def test_git_files_resolves_the_commit(repo: Path) -> None:
    commit = GitRepoFiles(repo, "HEAD", SubprocessRunner()).commit()
    assert len(commit) == 40


def test_an_unknown_ref_fails_naming_it(repo: Path) -> None:
    with pytest.raises(SourceError, match="no-such-ref"):
        GitRepoFiles(repo, "no-such-ref", SubprocessRunner()).paths()


class ScriptedRunner:
    """Answers `gh api <endpoint>` calls from a table; anything else fails like a 404."""

    def __init__(self, answers: Mapping[str, str]) -> None:
        self._answers = answers
        self.calls: list[Sequence[str]] = []

    def run(self, args: Sequence[str], cwd: Path | None = None) -> CommandResult:
        self.calls.append(args)
        endpoint = next(arg for arg in args[2:] if not arg.startswith("-") and "/" in arg)
        if endpoint in self._answers:
            return CommandResult(returncode=0, stdout=self._answers[endpoint], stderr="")
        return CommandResult(returncode=1, stdout="", stderr="gh: Not Found (HTTP 404)\n")


REPOSITORY = "acme/widgets"
NOW = datetime(2026, 12, 12, tzinfo=UTC)


def answers(**overrides: str) -> dict[str, str]:
    base = {
        "repos/acme/widgets": json.dumps(
            {
                "default_branch": "main",
                "security_and_analysis": {"secret_scanning": {"status": "enabled"}},
            }
        ),
        "repos/acme/widgets/rules/branches/main": json.dumps(
            [
                {"type": "deletion"},
                {"type": "pull_request", "parameters": {"required_approving_review_count": 1}},
            ]
        ),
        "repos/acme/widgets/branches/main": json.dumps({"protected": False}),
        "repos/acme/widgets/labels?per_page=100": "bug\narea: billing\n",
        "repos/acme/widgets/releases?per_page=100": json.dumps(
            [
                {"draft": False, "published_at": "2026-12-01T10:00:00Z"},
                {"draft": True, "published_at": None},
            ]
        ),
        "repos/acme/widgets/actions/runs?event=pull_request&status=success&per_page=100": (
            json.dumps(
                {
                    "workflow_runs": [
                        {
                            "head_sha": "a",
                            "run_attempt": 1,
                            "created_at": "2026-12-11T10:00:00Z",
                            "run_started_at": "2026-12-11T10:00:00Z",
                            "updated_at": "2026-12-11T10:05:00Z",
                        },
                        {
                            "head_sha": "a",
                            "run_attempt": 1,
                            "created_at": "2026-12-11T10:00:00Z",
                            "run_started_at": "2026-12-11T10:06:00Z",
                            "updated_at": "2026-12-11T10:08:00Z",
                        },
                        {
                            "head_sha": "b",
                            "run_attempt": 1,
                            "created_at": "2026-12-10T10:00:00Z",
                            "run_started_at": "2026-12-10T10:00:00Z",
                            "updated_at": "2026-12-10T10:03:00Z",
                        },
                    ]
                }
            )
        ),
    }
    base.update(overrides)
    return base


def test_reads_every_fact_from_the_github_api() -> None:
    facts = GitHubCliFactsSource(REPOSITORY, ScriptedRunner(answers())).fetch()
    assert facts.branch_protected is True
    assert facts.secret_scanning_enabled is True
    assert facts.label_names == ("bug", "area: billing")
    assert facts.release_dates == (datetime(2026, 12, 1, 10, tzinfo=UTC),)
    assert sorted(facts.pr_feedback_minutes or ()) == [3.0, 8.0]
    assert facts.notes == ()


CLASSIC_REVIEWS = "repos/acme/widgets/branches/main/protection/required_pull_request_reviews"


def test_a_pull_request_rule_without_approvals_does_not_require_reviews() -> None:
    runner = ScriptedRunner(
        answers(
            **{
                "repos/acme/widgets/rules/branches/main": json.dumps(
                    [{"type": "pull_request", "parameters": {"required_approving_review_count": 0}}]
                ),
            }
        )
    )
    assert GitHubCliFactsSource(REPOSITORY, runner).fetch().branch_protected is False


def test_classic_protection_passes_when_it_requires_an_approving_review() -> None:
    runner = ScriptedRunner(
        answers(
            **{
                "repos/acme/widgets/rules/branches/main": "[]",
                "repos/acme/widgets/branches/main": json.dumps({"protected": True}),
                CLASSIC_REVIEWS: json.dumps({"required_approving_review_count": 2}),
            }
        )
    )
    assert GitHubCliFactsSource(REPOSITORY, runner).fetch().branch_protected is True


def test_a_protected_flag_alone_does_not_prove_reviews_are_required() -> None:
    runner = ScriptedRunner(
        answers(
            **{
                "repos/acme/widgets/rules/branches/main": "[]",
                "repos/acme/widgets/branches/main": json.dumps({"protected": True}),
            }
        )
    )
    facts = GitHubCliFactsSource(REPOSITORY, runner).fetch()
    assert facts.branch_protected is None
    assert any("branch protection" in note for note in facts.notes)


def test_a_branch_name_with_a_slash_is_one_path_segment() -> None:
    table = {
        key.replace("branches/main", "branches/release%2Fstable"): value
        for key, value in answers().items()
    }
    table["repos/acme/widgets"] = json.dumps({"default_branch": "release/stable"})
    assert GitHubCliFactsSource(REPOSITORY, ScriptedRunner(table)).fetch().branch_protected is True


def test_a_github_enterprise_host_is_passed_to_every_call() -> None:
    runner = ScriptedRunner(answers())
    GitHubCliFactsSource(REPOSITORY, runner, host="github.acme.internal").fetch()
    assert runner.calls
    assert all("--hostname" in call and "github.acme.internal" in call for call in runner.calls)


def test_feedback_time_counts_queueing_and_skips_reruns() -> None:
    runs = {
        "workflow_runs": [
            {
                "head_sha": "a",
                "run_attempt": 1,
                "created_at": "2026-12-11T10:00:00Z",
                "run_started_at": "2026-12-11T10:10:00Z",
                "updated_at": "2026-12-11T10:12:00Z",
            },
            {
                "head_sha": "b",
                "run_attempt": 2,
                "created_at": "2026-12-10T10:00:00Z",
                "run_started_at": "2026-12-10T15:00:00Z",
                "updated_at": "2026-12-10T15:03:00Z",
            },
        ]
    }
    runner = ScriptedRunner(
        answers(
            **{
                "repos/acme/widgets/actions/runs?event=pull_request&status=success&per_page=100": (
                    json.dumps(runs)
                )
            }
        )
    )
    assert GitHubCliFactsSource(REPOSITORY, runner).fetch().pr_feedback_minutes == (12.0,)


def test_hidden_secret_scanning_settings_are_unknown() -> None:
    runner = ScriptedRunner(
        answers(**{"repos/acme/widgets": json.dumps({"default_branch": "main"})})
    )
    facts = GitHubCliFactsSource(REPOSITORY, runner).fetch()
    assert facts.secret_scanning_enabled is None
    assert any("secret scanning" in note for note in facts.notes)


def test_a_failed_call_leaves_its_fact_unknown_with_a_note() -> None:
    table = answers()
    del table["repos/acme/widgets/labels?per_page=100"]
    facts = GitHubCliFactsSource(REPOSITORY, ScriptedRunner(table)).fetch()
    assert facts.label_names is None
    assert any("labels" in note and "404" in note for note in facts.notes)
    assert facts.branch_protected is True


def test_an_unreadable_repository_leaves_every_fact_unknown() -> None:
    facts = GitHubCliFactsSource(REPOSITORY, ScriptedRunner({})).fetch()
    assert facts.branch_protected is None
    assert facts.label_names is None
    assert facts.pr_feedback_minutes is None


def test_rejects_a_malformed_repository_name() -> None:
    with pytest.raises(SourceError, match="owner/name"):
        GitHubCliFactsSource("widgets", ScriptedRunner({}))


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("git@github.com:acme/widgets.git", (Platform.GITHUB, "github.com", "acme/widgets")),
        ("https://github.com/acme/widgets", (Platform.GITHUB, "github.com", "acme/widgets")),
        ("ssh://git@github.com/acme/widgets.git", (Platform.GITHUB, "github.com", "acme/widgets")),
        (
            "https://gitlab.com/acme/data/widgets.git",
            (Platform.GITLAB, "gitlab.com", "acme/data/widgets"),
        ),
        (
            "git@gitlab.acme.internal:team/app.git",
            (Platform.GITLAB, "gitlab.acme.internal", "team/app"),
        ),
        ("https://codeberg.org/acme/widgets.git", (Platform.GITEA, "codeberg.org", "acme/widgets")),
        (
            "git@bitbucket.org:acme/widgets.git",
            (Platform.BITBUCKET, "bitbucket.org", "acme/widgets"),
        ),
        (
            "https://dev.azure.com/acme/proj/_git/widgets",
            (Platform.AZURE_DEVOPS, "dev.azure.com", "acme/proj/_git/widgets"),
        ),
    ],
)
def test_reads_the_hosted_repository_from_a_remote_url(
    url: str, expected: tuple[Platform, str, str]
) -> None:
    hosted = hosted_repository_from_remote(url)
    assert hosted is not None
    assert (hosted.platform, hosted.host, hosted.path) == expected


def test_an_unknown_host_is_not_a_hosted_repository() -> None:
    assert hosted_repository_from_remote("https://git.example.org/acme/widgets.git") is None


def test_git_files_read_text_at_the_ref(repo: Path) -> None:
    files = GitRepoFiles(repo, "HEAD", SubprocessRunner())
    assert files.read_text("src/app.py") == "import logging\n"


def test_reading_a_path_missing_at_the_ref_fails_naming_it(repo: Path) -> None:
    with pytest.raises(SourceError, match=r"uncommitted\.md"):
        GitRepoFiles(repo, "HEAD", SubprocessRunner()).read_text("uncommitted.md")


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("git@github.com:acme/widgets.git", Platform.GITHUB),
        ("https://gitlab.com/acme/widgets.git", Platform.GITLAB),
        ("git@gitlab.acme.internal:team/app.git", Platform.GITLAB),
        ("https://bitbucket.org/acme/widgets.git", Platform.BITBUCKET),
        ("https://codeberg.org/acme/widgets.git", Platform.GITEA),
        ("https://git.example.org/acme/widgets.git", None),
    ],
)
def test_reads_the_platform_from_a_remote_url(url: str, expected: Platform | None) -> None:
    assert platform_from_remote(url) is expected


def test_writer_creates_files_and_directories(tmp_path: Path) -> None:
    WorkingTreeWriter(tmp_path).write([GeneratedFile(".github/a.yml", "a: 1\n")])
    assert (tmp_path / ".github" / "a.yml").read_text() == "a: 1\n"


def test_writer_refuses_to_overwrite_and_writes_nothing(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("mine\n")
    files = [GeneratedFile("new.md", "x"), GeneratedFile("AGENTS.md", "theirs")]
    with pytest.raises(SourceError, match=r"AGENTS\.md"):
        WorkingTreeWriter(tmp_path).write(files)
    assert (tmp_path / "AGENTS.md").read_text() == "mine\n"
    assert not (tmp_path / "new.md").exists()


def test_writer_refuses_paths_outside_the_tree(tmp_path: Path) -> None:
    with pytest.raises(SourceError, match="outside"):
        WorkingTreeWriter(tmp_path / "repo").write([GeneratedFile("../escape.md", "x")])


GITLAB_PROJECT = "acme%2Fdata%2Fwidgets"
PIPELINE_QUERY = "source=merge_request_event&status=success&per_page=100"


def gitlab_answers(**overrides: str) -> dict[str, str]:
    base = {
        f"projects/{GITLAB_PROJECT}": json.dumps({"default_branch": "main"}),
        f"projects/{GITLAB_PROJECT}/protected_branches?per_page=100": json.dumps(
            [{"name": "main", "push_access_levels": [{"access_level": 0}]}]
        ),
        f"projects/{GITLAB_PROJECT}/approval_rules?per_page=100": json.dumps(
            [{"approvals_required": 1, "protected_branches": []}]
        ),
        f"projects/{GITLAB_PROJECT}/labels?per_page=100": json.dumps(
            [{"name": "bug"}, {"name": "area: api"}]
        ),
        f"projects/{GITLAB_PROJECT}/releases?per_page=100": json.dumps(
            [{"released_at": "2026-12-01T10:00:00Z"}]
        ),
        f"projects/{GITLAB_PROJECT}/pipelines?{PIPELINE_QUERY}": (
            json.dumps(
                [
                    {
                        "sha": "a",
                        "created_at": "2026-12-11T10:00:00Z",
                        "updated_at": "2026-12-11T10:04:00Z",
                    },
                    {
                        "sha": "a",
                        "created_at": "2026-12-11T10:00:00Z",
                        "updated_at": "2026-12-11T10:06:00Z",
                    },
                ]
            )
        ),
    }
    base.update(overrides)
    return base


class GlabScriptedRunner(ScriptedRunner):
    """Answers `glab api [--hostname h] <endpoint>` calls."""


def test_reads_every_fact_from_the_gitlab_api() -> None:
    runner = GlabScriptedRunner(gitlab_answers())
    facts = GitLabCliFactsSource("gitlab.com", "acme/data/widgets", runner).fetch()
    assert facts.branch_protected is True
    assert facts.label_names == ("bug", "area: api")
    assert facts.release_dates == (datetime(2026, 12, 1, 10, tzinfo=UTC),)
    assert facts.pr_feedback_minutes == (6.0,)
    assert facts.secret_scanning_enabled is None
    assert any("secret" in note for note in facts.notes)
    assert all(call[:2] == ["glab", "api"] for call in runner.calls)


def gitlab_protection(
    protected: Sequence[Mapping[str, object]],
    approval_rules: Sequence[Mapping[str, object]] | None,
) -> bool | None:
    table = gitlab_answers(
        **{f"projects/{GITLAB_PROJECT}/protected_branches?per_page=100": json.dumps(protected)}
    )
    if approval_rules is None:
        del table[f"projects/{GITLAB_PROJECT}/approval_rules?per_page=100"]
    else:
        table[f"projects/{GITLAB_PROJECT}/approval_rules?per_page=100"] = json.dumps(approval_rules)
    return (
        GitLabCliFactsSource("gitlab.com", "acme/data/widgets", GlabScriptedRunner(table))
        .fetch()
        .branch_protected
    )


NO_PUSH = [{"access_level": 0}]
ONE_APPROVAL = [{"approvals_required": 1, "protected_branches": []}]


def test_an_unprotected_gitlab_branch_is_not_protected() -> None:
    assert gitlab_protection([{"name": "develop", "push_access_levels": NO_PUSH}], []) is False


def test_a_gitlab_wildcard_rule_protects_the_branch() -> None:
    assert gitlab_protection([{"name": "*", "push_access_levels": NO_PUSH}], ONE_APPROVAL) is True


def test_a_gitlab_rule_that_allows_direct_pushes_does_not_require_reviews() -> None:
    rules = [{"name": "main", "push_access_levels": [{"access_level": 40}]}]
    assert gitlab_protection(rules, ONE_APPROVAL) is False


def test_a_gitlab_branch_without_a_required_approval_does_not_require_reviews() -> None:
    rules = [{"name": "main", "push_access_levels": NO_PUSH}]
    assert gitlab_protection(rules, [{"approvals_required": 0, "protected_branches": []}]) is False


def test_an_approval_rule_for_another_branch_does_not_count() -> None:
    rules = [{"name": "main", "push_access_levels": NO_PUSH}]
    approvals = [{"approvals_required": 2, "protected_branches": [{"name": "release/*"}]}]
    assert gitlab_protection(rules, approvals) is False


def test_unreadable_gitlab_approval_rules_leave_protection_unknown() -> None:
    assert gitlab_protection([{"name": "main", "push_access_levels": NO_PUSH}], None) is None


def test_a_self_hosted_gitlab_passes_its_hostname() -> None:
    runner = GlabScriptedRunner(gitlab_answers())
    GitLabCliFactsSource("gitlab.acme.internal", "acme/data/widgets", runner).fetch()
    assert all("--hostname" in call and "gitlab.acme.internal" in call for call in runner.calls)


@pytest.mark.parametrize(
    ("url", "adapter"),
    [
        ("git@github.com:acme/widgets.git", GitHubCliFactsSource),
        ("https://gitlab.com/acme/data/widgets.git", GitLabCliFactsSource),
    ],
)
def test_picks_the_facts_adapter_for_the_platform(url: str, adapter: type) -> None:
    hosted = hosted_repository_from_remote(url)
    assert hosted is not None
    assert isinstance(hosting_facts_source(hosted, ScriptedRunner({})), adapter)


def test_platforms_without_an_adapter_have_no_facts_source() -> None:
    hosted = hosted_repository_from_remote("https://codeberg.org/acme/widgets.git")
    assert hosted is not None
    assert hosting_facts_source(hosted, ScriptedRunner({})) is None
