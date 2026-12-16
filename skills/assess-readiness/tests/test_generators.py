import json

import pytest
from readiness.generators import (
    GeneratorError,
    UpdateTool,
    agents_md,
    codeowners,
    dependency_updates,
    devcontainer,
    env_template,
    issue_templates,
    labels,
    pr_template,
)
from readiness.model import Platform
from readiness.projectfacts import EnvVarUse, TaskCommand
from readiness.stack import Ecosystem, StackComponent

STACK = (
    StackComponent(Ecosystem.GITHUB_ACTIONS, ".", ".github/workflows/ci.yml", None),
    StackComponent(Ecosystem.PYTHON, ".", "pyproject.toml", "uv"),
    StackComponent(Ecosystem.PYTHON, "services/api", "services/api/pyproject.toml", "uv"),
    StackComponent(Ecosystem.NODE, "web", "web/package.json", "pnpm"),
    StackComponent(Ecosystem.JVM, "jobs", "jobs/build.gradle.kts", "gradle"),
    StackComponent(Ecosystem.DOCKER, "web", "web/Dockerfile", None),
)


def only(files: tuple, path: str) -> str:
    [match] = [file.content for file in files if file.path == path]
    return match


def test_dependabot_has_one_entry_per_ecosystem_with_its_directories() -> None:
    text = only(
        dependency_updates(STACK, UpdateTool.DEPENDABOT, automerge=False, platform=Platform.GITHUB),
        ".github/dependabot.yml",
    )
    assert 'package-ecosystem: "uv"' in text
    assert '      - "/"\n      - "/services/api"' in text
    assert 'package-ecosystem: "npm"' in text
    assert 'package-ecosystem: "gradle"' in text
    assert 'package-ecosystem: "github-actions"' in text
    assert 'package-ecosystem: "docker"' in text
    assert text.count("package-ecosystem") == 5


def test_dependabot_automerge_adds_a_workflow_for_patch_updates() -> None:
    files = dependency_updates(
        STACK, UpdateTool.DEPENDABOT, automerge=True, platform=Platform.GITHUB
    )
    workflow = only(files, ".github/workflows/dependabot-automerge.yml")
    assert "version-update:semver-patch" in workflow
    assert "gh pr merge --auto" in workflow
    assert "<pin-to-commit-sha>" in workflow
    # Dependabot's pull_request runs get a read-only token; this workflow runs no PR code.
    assert "on: pull_request_target" in workflow
    assert "actions/checkout" not in workflow


def test_renovate_config_automerges_patches_only_when_asked() -> None:
    plain = json.loads(
        only(
            dependency_updates(
                STACK, UpdateTool.RENOVATE, automerge=False, platform=Platform.GITLAB
            ),
            "renovate.json",
        )
    )
    assert plain["extends"] == ["config:recommended"]
    assert "packageRules" not in plain
    merged = json.loads(
        only(
            dependency_updates(
                STACK, UpdateTool.RENOVATE, automerge=True, platform=Platform.GITLAB
            ),
            "renovate.json",
        )
    )
    assert merged["packageRules"][0]["matchUpdateTypes"] == ["patch"]
    assert merged["packageRules"][0]["automerge"] is True


def test_dependency_updates_need_a_detected_ecosystem() -> None:
    with pytest.raises(GeneratorError, match="no supported ecosystem"):
        dependency_updates((), UpdateTool.DEPENDABOT, automerge=False, platform=Platform.GITHUB)


@pytest.mark.parametrize(
    ("platform", "path"),
    [
        (Platform.GITHUB, ".github/pull_request_template.md"),
        (Platform.GITLAB, ".gitlab/merge_request_templates/Default.md"),
        (Platform.GITEA, ".gitea/pull_request_template.md"),
        (Platform.AZURE_DEVOPS, ".azuredevops/pull_request_template.md"),
    ],
)
def test_pr_template_path_follows_the_platform(platform: Platform, path: str) -> None:
    [file] = pr_template(platform)
    assert file.path == path
    assert "## Testing" in file.content


def test_github_issue_templates_are_forms_with_a_chooser_config() -> None:
    paths = {file.path for file in issue_templates(Platform.GITHUB)}
    assert paths == {
        ".github/ISSUE_TEMPLATE/bug.yml",
        ".github/ISSUE_TEMPLATE/feature.yml",
        ".github/ISSUE_TEMPLATE/task.yml",
        ".github/ISSUE_TEMPLATE/config.yml",
    }


def test_gitlab_issue_templates_are_markdown() -> None:
    paths = {file.path for file in issue_templates(Platform.GITLAB)}
    assert paths == {
        ".gitlab/issue_templates/Bug.md",
        ".gitlab/issue_templates/Feature.md",
        ".gitlab/issue_templates/Task.md",
    }


def test_labels_cover_type_priority_status_and_an_area_per_component() -> None:
    text = only(labels(STACK, Platform.GITHUB), ".github/labels.yml")
    for name in [
        "type: bug",
        "priority: p1",
        "status: blocked",
        "area: services/api",
        "area: web",
        "area: jobs",
        "area: ci",
    ]:
        assert f'- name: "{name}"' in text
    assert text.count('"area: web"') == 1


def test_env_template_lists_each_variable_with_where_it_is_read() -> None:
    uses = (
        EnvVarUse("DATABASE_URL", "app/db.py"),
        EnvVarUse("STRIPE_API_KEY", "app/pay.ts"),
    )
    text = only(env_template(uses), ".env.example")
    assert "# read in app/db.py\nDATABASE_URL=\n" in text
    assert "STRIPE_API_KEY=" in text
    assert "secret" in text.split("STRIPE_API_KEY")[0].rsplit("\n\n", 1)[-1]


def test_env_template_needs_at_least_one_variable() -> None:
    with pytest.raises(GeneratorError, match="no environment variables"):
        env_template(())


def test_devcontainer_adds_a_feature_and_setup_command_per_component() -> None:
    document = json.loads(only(devcontainer(STACK), ".devcontainer/devcontainer.json"))
    assert document["image"].startswith("mcr.microsoft.com/devcontainers/base")
    features = document["features"]
    assert "ghcr.io/devcontainers/features/python:1" in features
    assert "ghcr.io/devcontainers/features/node:1" in features
    assert "ghcr.io/devcontainers/features/java:1" in features
    assert "ghcr.io/devcontainers/features/docker-in-docker:2" in features
    command = document["postCreateCommand"]
    assert "pipx install uv" in command
    assert "uv sync" in command
    assert "(cd services/api && uv sync)" in command
    assert "(cd web && corepack enable && pnpm install --frozen-lockfile)" in command


def test_devcontainer_needs_a_detected_ecosystem() -> None:
    with pytest.raises(GeneratorError, match="no supported ecosystem"):
        devcontainer(())


def test_codeowners_assigns_the_default_and_each_given_path() -> None:
    [file] = codeowners(Platform.GITHUB, ("@acme/core",), {"web": "@acme/frontend"})
    assert file.path == ".github/CODEOWNERS"
    assert "* @acme/core\n" in file.content
    assert "/web @acme/frontend\n" in file.content


def test_codeowners_keeps_files_as_files_and_directories_as_directories() -> None:
    [file] = codeowners(
        Platform.GITHUB, ("@acme/core",), {"pyproject.toml": "@acme/build", "web/": "@acme/fe"}
    )
    assert "/pyproject.toml @acme/build\n" in file.content
    assert "/web/ @acme/fe\n" in file.content


def test_codeowners_rejects_an_owner_without_an_at_sign() -> None:
    with pytest.raises(GeneratorError, match="owner"):
        codeowners(Platform.GITHUB, ("acme",), {})


def test_agents_md_lists_commands_layout_and_marks_what_a_person_fills() -> None:
    commands = (
        TaskCommand("make test", "Run the tests"),
        TaskCommand("pnpm --dir web run build", ""),
    )
    [file] = agents_md(STACK, commands, ("services", "web", "jobs"))
    assert file.path == "AGENTS.md"
    assert "- `make test`: Run the tests" in file.content
    assert "- `pnpm --dir web run build`" in file.content
    assert "`services/`" in file.content
    assert "python (uv)" in file.content
    assert "<!-- fill:" in file.content


WORKSPACE = (
    StackComponent(Ecosystem.PYTHON, ".", "pyproject.toml", "uv"),
    StackComponent(Ecosystem.PYTHON, "packages/a", "packages/a/pyproject.toml", "uv", "."),
)


def test_workspace_members_are_covered_by_their_root() -> None:
    text = only(
        dependency_updates(
            WORKSPACE, UpdateTool.DEPENDABOT, automerge=False, platform=Platform.GITHUB
        ),
        ".github/dependabot.yml",
    )
    assert "/packages/a" not in text
    command = json.loads(only(devcontainer(WORKSPACE), ".devcontainer/devcontainer.json"))[
        "postCreateCommand"
    ]
    assert command == "pipx install uv && uv sync"


def test_codeowners_accepts_several_default_owners() -> None:
    [file] = codeowners(Platform.GITHUB, ("@m-puchala", "@haxoza"), {})
    assert "* @m-puchala @haxoza\n" in file.content


def test_codeowners_needs_a_default_owner() -> None:
    with pytest.raises(GeneratorError, match="owner"):
        codeowners(Platform.GITHUB, (), {})


def test_gitea_issue_templates_are_forms_under_gitea() -> None:
    paths = {file.path for file in issue_templates(Platform.GITEA)}
    assert ".gitea/ISSUE_TEMPLATE/bug.yaml" in paths


@pytest.mark.parametrize(
    ("platform", "path"),
    [
        (Platform.GITHUB, ".github/CODEOWNERS"),
        (Platform.GITLAB, ".gitlab/CODEOWNERS"),
        (Platform.GITEA, ".gitea/CODEOWNERS"),
        (Platform.BITBUCKET, ".bitbucket/CODEOWNERS"),
    ],
)
def test_codeowners_path_follows_the_platform(platform: Platform, path: str) -> None:
    [file] = codeowners(platform, ("@acme/core",), {})
    assert file.path == path


@pytest.mark.parametrize(
    ("generator", "platform"),
    [
        (pr_template, Platform.BITBUCKET),
        (issue_templates, Platform.BITBUCKET),
        (issue_templates, Platform.AZURE_DEVOPS),
    ],
)
def test_platforms_keeping_it_in_settings_get_a_clear_error(generator, platform: Platform) -> None:
    with pytest.raises(GeneratorError, match="settings"):
        generator(platform)


def test_labels_are_settings_on_platforms_without_labels() -> None:
    with pytest.raises(GeneratorError, match="labels"):
        labels(STACK, Platform.BITBUCKET)


def test_dependabot_is_only_offered_on_github() -> None:
    with pytest.raises(GeneratorError, match="Renovate"):
        dependency_updates(STACK, UpdateTool.DEPENDABOT, automerge=False, platform=Platform.GITLAB)


def test_area_labels_skip_components_nested_in_another() -> None:
    stack = (
        StackComponent(Ecosystem.TERRAFORM, "terraform/aws", "terraform/aws/main.tf", None),
        StackComponent(
            Ecosystem.TERRAFORM,
            "terraform/aws/modules/host",
            "terraform/aws/modules/host/main.tf",
            None,
        ),
        StackComponent(Ecosystem.PYTHON, "packages/api", "packages/api/pyproject.toml", "uv"),
    )
    text = only(labels(stack, Platform.GITHUB), ".github/labels.yml")
    assert '"area: terraform/aws"' in text
    assert "modules/host" not in text
    assert '"area: packages/api"' in text


def test_devcontainer_quotes_directories_in_the_setup_command() -> None:
    stack = (StackComponent(Ecosystem.PYTHON, "services/order api", "x/pyproject.toml", "uv"),)
    command = json.loads(only(devcontainer(stack), ".devcontainer/devcontainer.json"))[
        "postCreateCommand"
    ]
    assert "(cd 'services/order api' && uv sync)" in command


@pytest.mark.parametrize(
    ("component", "setup"),
    [
        (
            StackComponent(Ecosystem.PYTHON, ".", "requirements.txt", "pip"),
            "python -m pip install -r requirements.txt",
        ),
        (
            StackComponent(Ecosystem.PYTHON, "svc", "svc/requirements-dev.txt", "pip"),
            "(cd svc && python -m pip install -r requirements-dev.txt)",
        ),
        (
            StackComponent(Ecosystem.PYTHON, ".", "pyproject.toml", "pip"),
            "python -m pip install -e .",
        ),
        (
            StackComponent(Ecosystem.PYTHON, ".", "setup.py", "pip"),
            "python -m pip install -e .",
        ),
    ],
)
def test_devcontainer_installs_pip_projects_from_their_manifest(
    component: StackComponent, setup: str
) -> None:
    command = json.loads(only(devcontainer((component,)), ".devcontainer/devcontainer.json"))[
        "postCreateCommand"
    ]
    assert command == setup


COMPOSE = (StackComponent(Ecosystem.DOCKER, ".", "docker-compose.yml", "compose"),)


def test_a_compose_only_repository_gets_docker_in_the_dev_container() -> None:
    features = json.loads(only(devcontainer(COMPOSE), ".devcontainer/devcontainer.json"))[
        "features"
    ]
    assert "ghcr.io/devcontainers/features/docker-in-docker:2" in features


def test_dependabot_updates_compose_images_with_its_compose_ecosystem() -> None:
    text = only(
        dependency_updates(
            COMPOSE, UpdateTool.DEPENDABOT, automerge=False, platform=Platform.GITHUB
        ),
        ".github/dependabot.yml",
    )
    assert 'package-ecosystem: "docker-compose"' in text
