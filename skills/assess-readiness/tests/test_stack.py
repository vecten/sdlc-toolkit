import pytest
from readiness.stack import Ecosystem, StackComponent, detect_stack


def components(*paths: str) -> set[tuple[str, str, str | None]]:
    return {
        (component.ecosystem.value, component.directory, component.package_manager)
        for component in detect_stack(paths)
    }


@pytest.mark.parametrize(
    ("paths", "expected"),
    [
        (["pyproject.toml", "uv.lock"], ("python", ".", "uv")),
        (["pyproject.toml", "poetry.lock"], ("python", ".", "poetry")),
        (["requirements.txt"], ("python", ".", "pip")),
        (["web/package.json", "web/pnpm-lock.yaml"], ("node", "web", "pnpm")),
        (["package.json", "yarn.lock"], ("node", ".", "yarn")),
        (["package.json", "bun.lock"], ("node", ".", "bun")),
        (["package.json"], ("node", ".", "npm")),
        (["svc/go.mod", "svc/go.sum"], ("go", "svc", "go")),
        (["Cargo.toml", "Cargo.lock"], ("rust", ".", "cargo")),
        (["pom.xml"], ("jvm", ".", "maven")),
        (["build.gradle.kts"], ("jvm", ".", "gradle")),
        (["Gemfile"], ("ruby", ".", "bundler")),
        (["src/App/App.csproj"], ("dotnet", "src/App", "nuget")),
        (["composer.json"], ("php", ".", "composer")),
        (["infra/main.tf"], ("terraform", "infra", None)),
        (["images/api/Dockerfile"], ("docker", "images/api", None)),
        (["docker-compose.yml"], ("docker", ".", "compose")),
        (["deploy/compose.yaml"], ("docker", "deploy", "compose")),
        ([".github/workflows/ci.yml"], ("github_actions", ".", None)),
    ],
)
def test_detects_each_ecosystem_and_package_manager(
    paths: list[str], expected: tuple[str, str, str | None]
) -> None:
    assert expected in components(*paths)


def test_one_component_per_ecosystem_and_directory() -> None:
    assert components("setup.py", "pyproject.toml", "requirements.txt") == {("python", ".", "pip")}


@pytest.mark.parametrize(
    "path",
    [
        "node_modules/left-pad/package.json",
        "tests/fixtures/app/pyproject.toml",
        "pkg/testdata/go.mod",
        "vendor/github.com/x/go.mod",
        "src/scaffold/template/pyproject.toml",
        "src/extension_skeleton/pyproject.toml",
        "examples/demo/package.json",
    ],
)
def test_ignores_vendored_fixture_template_and_example_manifests(path: str) -> None:
    assert detect_stack([path]) == ()


def test_components_are_sorted_by_directory_then_ecosystem() -> None:
    detected = detect_stack(["web/package.json", "pyproject.toml", "Dockerfile"])
    assert [(component.directory, component.ecosystem) for component in detected] == [
        (".", Ecosystem.DOCKER),
        (".", Ecosystem.PYTHON),
        ("web", Ecosystem.NODE),
    ]
    assert detected[1] == StackComponent(
        ecosystem=Ecosystem.PYTHON,
        directory=".",
        manifest="pyproject.toml",
        package_manager="pip",
    )


def test_workspace_members_inherit_the_root_lockfile() -> None:
    detected = detect_stack(["pyproject.toml", "uv.lock", "packages/a/pyproject.toml"])
    member = next(component for component in detected if component.directory == "packages/a")
    assert member.package_manager == "uv"
    assert member.workspace_root == "."
    root = next(component for component in detected if component.directory == ".")
    assert root.workspace_root is None


@pytest.mark.parametrize("path", ["infra/tests/child/main.tf", "web/__tests__/package.json"])
def test_ignores_manifests_under_test_directories(path: str) -> None:
    assert detect_stack([path]) == ()


def test_a_project_with_its_own_npm_lockfile_is_not_a_workspace_member() -> None:
    detected = detect_stack(
        [
            "package.json",
            "pnpm-lock.yaml",
            "tools/widget/package.json",
            "tools/widget/package-lock.json",
        ]
    )
    widget = next(component for component in detected if component.directory == "tools/widget")
    assert widget.package_manager == "npm"
    assert widget.workspace_root is None
