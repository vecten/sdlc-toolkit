import pytest
from fakes import InMemoryRepoFiles
from readiness.projectfacts import (
    EnvVarUse,
    ProjectFactsError,
    TaskCommand,
    find_env_vars,
    find_task_commands,
)


def names(files: dict[str, str]) -> list[str]:
    return [use.name for use in find_env_vars(InMemoryRepoFiles(files))]


def test_finds_environment_reads_in_many_languages() -> None:
    files = {
        "a.py": 'os.environ["PY_A"]; os.environ.get("PY_B"); os.getenv("PY_C")',
        "b.ts": "process.env.JS_A; process.env['JS_B']; import.meta.env.VITE_C",
        "c.go": 'os.Getenv("GO_A"); os.LookupEnv("GO_B")',
        "d.rs": 'env::var("RS_A"); env!("RS_B")',
        "e.rb": 'ENV["RB_A"]; ENV.fetch("RB_B")',
        "F.java": 'System.getenv("JAVA_A")',
        "G.cs": 'Environment.GetEnvironmentVariable("CS_A")',
        "h.php": 'getenv("PHP_A"); $_ENV["PHP_B"]',
        "compose.yaml": "image: x\nenvironment:\n  - DSN=${COMPOSE_A:-postgres://}\n",
    }
    assert names(files) == sorted(
        [
            "PY_A",
            "PY_B",
            "PY_C",
            "JS_A",
            "JS_B",
            "VITE_C",
            "GO_A",
            "GO_B",
            "RS_A",
            "RS_B",
            "RB_A",
            "RB_B",
            "JAVA_A",
            "CS_A",
            "PHP_A",
            "PHP_B",
            "COMPOSE_A",
        ]
    )


def test_each_variable_keeps_the_first_file_reading_it() -> None:
    files = {"b.py": 'os.getenv("TOKEN")', "a.py": 'os.getenv("TOKEN")'}
    assert find_env_vars(InMemoryRepoFiles(files)) == (EnvVarUse("TOKEN", "a.py"),)


def test_ignores_tests_and_platform_variables() -> None:
    files = {
        "tests/test_a.py": 'os.getenv("ONLY_IN_TESTS")',
        "app.py": (
            'os.getenv("HOME"); os.getenv("GITHUB_TOKEN"); os.getenv("MAKE"); os.getenv("APP_MODE")'
        ),
    }
    assert names(files) == ["APP_MODE"]


def test_reads_make_targets_with_help_comments() -> None:
    files = {"Makefile": "test: ## Run the tests\n\tpytest\nlint:\n\truff .\n.PHONY: test\n"}
    assert find_task_commands(InMemoryRepoFiles(files)) == (
        TaskCommand("make test", "Run the tests"),
    )


def test_reads_every_make_target_when_none_has_help() -> None:
    files = {"Makefile": "VAR := 1\nbuild: deps\n\tgo build\ndeps:\n\tgo mod download\n"}
    commands = find_task_commands(InMemoryRepoFiles(files))
    assert [command.command for command in commands] == ["make build", "make deps"]


def test_reads_package_scripts_with_the_detected_package_manager() -> None:
    files = {
        "web/package.json": '{"scripts": {"test": "vitest", "build": "vite build"}}',
        "web/pnpm-lock.yaml": "",
    }
    commands = find_task_commands(InMemoryRepoFiles(files))
    assert [command.command for command in commands] == [
        "pnpm --dir web run build",
        "pnpm --dir web run test",
    ]


def test_reads_justfile_recipes_and_skips_assignments() -> None:
    files = {"justfile": "version := '1'\n# Run tests\ntest *args:\n  cargo test {{args}}\n"}
    assert find_task_commands(InMemoryRepoFiles(files)) == (TaskCommand("just test", "Run tests"),)


def test_an_unparseable_package_json_fails_naming_it() -> None:
    with pytest.raises(ProjectFactsError, match=r"web/package\.json"):
        find_task_commands(InMemoryRepoFiles({"web/package.json": "{"}))
