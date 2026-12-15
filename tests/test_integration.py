import json
from pathlib import Path
from pytest_flakiness.flakiness_report import FlakinessReport, FKTest
from pytest_flakiness.options import resolve


def generate_json(
    pytester,
    str,
    subdirectory: str | None = None,
    extra_args: list[str] | None = None,
    ini: str | None = None,
    pyproject: str | None = None,
) -> FlakinessReport:
    # 1. Create a dummy test file so pytest has something to run
    if subdirectory:
        pytester.mkdir(subdirectory)
        pytester.makepyfile(**{f"{subdirectory}/test_file": str})
    else:
        pytester.makepyfile(str)

    # 1b. Optionally write an ini config file so we can exercise ini-based options.
    if ini is not None:
        pytester.makeini(ini)
    if pyproject is not None:
        pytester.makepyprojecttoml(pyproject)

    # 2. Define the output directory name
    output_dir_name = "my_flake_report"

    # 3. Run pytest
    args = [
        f"--flakiness-output-dir={output_dir_name}",
        "--flakiness-commit-id=deadbeef",
        f"--flakiness-git-root={Path.cwd()}",
        "--flakiness-disable-upload",
    ]
    if extra_args:
        args.extend(extra_args)
    pytester.runpytest_subprocess(*args)

    # 5. Construct the path to the expected report file
    # pytester.path points to the temporary root of this test run
    report_file = pytester.path / output_dir_name / "report.json"

    # 6. Assert the file exists
    assert report_file.exists(), f"Report file not found at {report_file}"
    with open(report_file, "r") as f:
        data = json.load(f)
    return data


def assert_first_test(json: FlakinessReport):
    test = json.get("tests", [])[0]
    assert test
    return test


def assert_last_attempt(test: FKTest):
    attempt = test["attempts"][-1]
    assert attempt
    return attempt


def test_sanity(pytester):
    """
    Test that the flakiness plugin writes report.json to the specified directory.
    """
    json = generate_json(
        pytester,
        """
        def test_dummy_pass():
            assert True
    """,
    )
    assert json["category"] == "pytest"
    assert len(json["environments"]) == 1
    assert len(json.get("tests", [])) == 1
    assert len(json.get("suites", [])) == 0

    test = assert_first_test(json)
    last_attempt = assert_last_attempt(test)
    assert len(test["attempts"]) == 1

    assert last_attempt["status"] == "passed"
    assert last_attempt["expectedStatus"] == "passed"
    assert last_attempt["environmentIdx"] == 0  # Should point to the first env

    # --- 2. Assert Timing Logic ---
    # Timestamps should be non-zero integers (Unix MS)
    assert isinstance(json["startTimestamp"], int)
    assert json["startTimestamp"] > 0
    assert isinstance(json["duration"], int)
    assert json["duration"] >= 0

    # The attempt duration should be recorded
    assert isinstance(last_attempt["duration"], int)
    assert last_attempt["duration"] >= 0

    # --- 3. Assert Location Details ---
    # You checked line/file, checking column ensures the parser is precise
    location = test.get("location")
    assert location is not None
    assert location["file"] == "test_sanity.py"
    assert location["line"] == 1
    assert isinstance(location["column"], int)
    assert location["column"] > 0

    # --- 4. Assert Environment Data ---
    # Verify the plugin captured basic OS info (if your plugin does that)
    env = json["environments"][0]
    assert env["name"]  # Ensure name is not empty string

    # systemData is 'NotRequired' in schema, but good to check if your plugin supports it
    if "systemData" in env:
        sys_data = env["systemData"]
        assert isinstance(sys_data.get("osName"), str)


def test_skip_with_reason(pytester):
    json = generate_json(
        pytester,
        """
        import pytest

        @pytest.mark.skip(reason="no way of currently testing this")
        def test_should_be_skipped():
            assert False
    """,
    )

    test = assert_first_test(json)
    last_attempt = assert_last_attempt(test)
    assert last_attempt["status"] == "skipped"

    annotations = last_attempt.get("annotations", [])
    assert len(annotations) == 1
    assert annotations[0]["type"] == "skip"
    assert (
        annotations[0].get("description", None)
        == "Skipped: no way of currently testing this"
    )


def test_skip_no_reason(pytester):
    json = generate_json(
        pytester,
        """
        import pytest

        @pytest.mark.skip
        def test_should_be_skipped():
            assert False
    """,
    )
    test = assert_first_test(json)
    last_attempt = assert_last_attempt(test)
    assert last_attempt["status"] == "skipped"

    annotations = last_attempt.get("annotations", [])
    assert len(annotations) == 1
    assert annotations[0]["type"] == "skip"
    assert annotations[0].get("description", None) == "Skipped: unconditional skip"


def test_skip_dynamic(pytester):
    json = generate_json(
        pytester,
        """
        import pytest

        def test_should_be_skipped():
            pytest.skip("This test is skipped dynamically")
    """,
    )
    test = assert_first_test(json)
    last_attempt = assert_last_attempt(test)
    assert last_attempt["status"] == "skipped"
    assert last_attempt["expectedStatus"] == "skipped"

    annotations = last_attempt.get("annotations", [])
    assert len(annotations) == 1
    assert annotations[0]["type"] == "skip"
    assert (
        annotations[0].get("description", None)
        == "Skipped: This test is skipped dynamically"
    )


def test_tags(pytester):
    json = generate_json(
        pytester,
        """
        import pytest

        @pytest.mark.smoke
        @pytest.mark.foo
        def test_should_work():
            assert False
    """,
    )
    test = assert_first_test(json)
    last_attempt = assert_last_attempt(test)
    assert last_attempt["status"] == "failed"
    assert last_attempt["expectedStatus"] == "passed"

    tags = test.get("tags", [])
    assert len(tags) == 2
    assert "smoke" in tags
    assert "foo" in tags


def test_xfail(pytester):
    json = generate_json(
        pytester,
        """
        import pytest
        
        @pytest.mark.xfail
        def test_fails():
            assert False
    """,
    )
    test = assert_first_test(json)
    attempt = assert_last_attempt(test)
    assert attempt["expectedStatus"] == "failed"
    assert attempt["status"] == "skipped"


def test_owner(pytester):
    json = generate_json(
        pytester,
        """
        import pytest

        @pytest.mark.owner("johndoe")
        def test_should_work():
            assert True
    """,
    )
    test = assert_first_test(json)
    last_attempt = assert_last_attempt(test)

    tags = test.get("tags", [])
    assert len(tags) == 0

    annotations = last_attempt.get("annotations", [])
    assert len(annotations) == 1
    assert annotations[0]["type"] == "owner"
    assert annotations[0].get("description", None) == "johndoe"


def test_record_property(pytester):
    json = generate_json(
        pytester,
        """
        import pytest

        def test_should_work(record_property):
            record_property("jira", "BUG-123")
    """,
    )
    test = assert_first_test(json)
    last_attempt = assert_last_attempt(test)

    annotations = last_attempt.get("annotations", [])
    assert len(annotations) == 1
    assert annotations[0]["type"] == "jira"
    assert annotations[0].get("description", None) == "BUG-123"


def test_parametrization_unnamed(pytester):
    json = generate_json(
        pytester,
        """
        import pytest
        
        @pytest.mark.parametrize("has_server", [True, False])
        def test_should_work(has_server):
            assert True
    """,
    )
    tests = json.get("tests", [])
    assert len(tests) == 2
    assert tests[0]["title"] == "test_should_work[True]"
    assert tests[1]["title"] == "test_should_work[False]"


def test_parametrization_named(pytester):
    json = generate_json(
        pytester,
        """
        import pytest

        @pytest.mark.parametrize("has_server", [True, False], ids=["Without Server", "With Server"])
        def test_should_work(has_server):
            assert True
    """,
    )
    tests = json.get("tests", [])
    assert len(tests) == 2
    assert tests[0]["title"] == "test_should_work[Without Server]"
    assert tests[1]["title"] == "test_should_work[With Server]"


def test_exception_saved_as_error(pytester):
    """Test that exceptions are properly captured as error objects."""
    json = generate_json(
        pytester,
        """
        def test_fails_with_exception():
            assert 1 == 2, "Expected values to match"
    """,
    )

    test = assert_first_test(json)
    last_attempt = assert_last_attempt(test)

    # Assert the test failed
    assert last_attempt["status"] == "failed"

    # Assert errors list exists and has one error
    errors = last_attempt.get("errors", [])
    assert len(errors) == 1

    error = errors[0]

    # Assert error has a message
    assert "message" in error
    assert "Expected values to match" in error["message"]

    # Assert error has a stack trace
    assert "stack" in error
    assert len(error["stack"]) > 0


def test_stdout_captured(pytester):
    """Test that stdout is properly captured and reported."""
    json = generate_json(
        pytester,
        """
        def test_with_stdout():
            print("Hello from test")
            print("Multiple lines")
            assert True
    """,
    )

    test = assert_first_test(json)
    last_attempt = assert_last_attempt(test)

    # Assert the test passed
    assert last_attempt["status"] == "passed"

    # Assert stdout exists and has content
    stdout = last_attempt.get("stdout", [])
    assert len(stdout) > 0

    # Stdout should be a list of STDIOEntry (text entries)
    assert "text" in stdout[0]
    stdout_text = stdout[0]["text"]

    # Verify our print statements are captured
    assert "Hello from test" in stdout_text
    assert "Multiple lines" in stdout_text


def test_fk_env_variables_propagated(pytester, monkeypatch):
    """Test that FK_ENV_* environment variables are propagated to metadata."""
    # Set FK_ENV_* variables
    monkeypatch.setenv("FK_ENV_BUILD_ID", "12345")
    monkeypatch.setenv("FK_ENV_BRANCH", "main")
    monkeypatch.setenv("FK_ENV_CI_RUNNER", "github-actions")

    json = generate_json(
        pytester,
        """
        def test_dummy():
            assert True
    """,
    )

    # Assert we have one environment
    assert len(json["environments"]) == 1
    env = json["environments"][0]

    # Assert metadata exists
    user_data = env.get("metadata", {})
    assert user_data is not None

    # Assert FK_ENV_* variables are propagated with lowercase keys (prefix removed)
    assert user_data.get("build_id") == "12345"
    assert user_data.get("branch") == "main"
    assert user_data.get("ci_runner") == "github-actions"

    # Assert python_version is also included
    assert "python_version" in user_data


def test_git_file_path_uses_forward_slashes(pytester):
    """GitFilePath should always use forward slashes, even on Windows."""
    json = generate_json(
        pytester,
        """
        def test_dummy_pass():
            assert True
    """,
        subdirectory="subdir",
    )

    test = assert_first_test(json)
    location = test.get("location")
    assert location is not None
    assert location["file"] == "subdir/test_file.py"
    assert "\\" not in location["file"]


def test_git_root_defaults_to_cwd_without_git(pytester, monkeypatch):
    monkeypatch.delenv("FLAKINESS_GIT_ROOT", raising=False)
    monkeypatch.setenv("FLAKINESS_COMMIT_ID", "deadbeef")
    monkeypatch.setenv("PATH", "")
    pytester.mkdir("tests")
    pytester.makepyfile(**{"tests/test_file": "def test_dummy(): pass"})
    result = pytester.runpytest_subprocess(
        "--flakiness-disable-upload",
        "--flakiness-output-dir=out",
        "--rootdir=tests",
        "tests",
    )
    result.assert_outcomes(passed=1)
    report = json.loads((pytester.path / "out" / "report.json").read_text())
    assert report["commitId"] == "deadbeef"
    assert report["tests"][0]["location"]["file"] == "tests/test_file.py"


def test_title_from_cli_option(pytester):
    """Test that --flakiness-title sets the title in the report."""
    json = generate_json(
        pytester,
        """
        def test_dummy():
            assert True
    """,
        extra_args=["--flakiness-title=Shard 1/4 — Linux Chrome"],
    )
    assert json.get("title") == "Shard 1/4 — Linux Chrome"


def test_title_from_env_variable(pytester, monkeypatch):
    """Test that FLAKINESS_TITLE env variable sets the title in the report."""
    monkeypatch.setenv("FLAKINESS_TITLE", "My CI Run")
    json = generate_json(
        pytester,
        """
        def test_dummy():
            assert True
    """,
    )
    assert json.get("title") == "My CI Run"


def test_title_not_set_by_default(pytester, monkeypatch):
    """Test that title is absent when not explicitly set."""
    monkeypatch.delenv("FLAKINESS_TITLE", raising=False)
    json = generate_json(
        pytester,
        """
        def test_dummy():
            assert True
    """,
    )
    assert "title" not in json


def test_env_is_frozen_at_session_start(pytester, monkeypatch):
    """Mutating a FLAKINESS_* env var *during* the test run must not change the
    resolved config. It is snapshotted once, before any test executes, so the
    report stays consistent with the configuration the session started with."""
    monkeypatch.setenv("FLAKINESS_TITLE", "Original Title")
    json = generate_json(
        pytester,
        """
        import os

        def test_mutates_env():
            # A user test mutating the environment must not retroactively change
            # which title (or endpoint/token/output dir) the reporter uses.
            os.environ["FLAKINESS_TITLE"] = "Mutated Title"
            assert True
    """,
    )
    assert json.get("title") == "Original Title"


def test_name_from_ini(pytester, monkeypatch):
    """Test that flakiness_name can be set from an ini file."""
    monkeypatch.delenv("FLAKINESS_NAME", raising=False)
    json = generate_json(
        pytester,
        """
        def test_dummy():
            assert True
    """,
        ini="[pytest]\nflakiness_name = from-ini\n",
    )
    assert json["category"] == "from-ini"


def test_title_from_ini(pytester, monkeypatch):
    """Test that flakiness_title can be set from an ini file."""
    monkeypatch.delenv("FLAKINESS_TITLE", raising=False)
    json = generate_json(
        pytester,
        """
        def test_dummy():
            assert True
    """,
        ini="[pytest]\nflakiness_title = Title From Ini\n",
    )
    assert json.get("title") == "Title From Ini"


def test_title_from_pyproject_ini_options(pytester, monkeypatch):
    """flakiness_title can be set from the [tool.pytest.ini_options] table (ini-compat mode)."""
    monkeypatch.delenv("FLAKINESS_TITLE", raising=False)
    json = generate_json(
        pytester,
        """
        def test_dummy():
            assert True
    """,
        pyproject='[tool.pytest.ini_options]\nflakiness_title = "Title From Pyproject"\n',
    )
    assert json.get("title") == "Title From Pyproject"


def test_config_from_pyproject_native_toml(pytester, monkeypatch):
    """flakiness options can be set from the native [tool.pytest] table (pytest 9+)."""
    monkeypatch.delenv("FLAKINESS_TITLE", raising=False)
    monkeypatch.delenv("FLAKINESS_NAME", raising=False)
    json = generate_json(
        pytester,
        """
        def test_dummy():
            assert True
    """,
        pyproject=(
            "[tool.pytest]\n"
            'flakiness_title = "Native TOML Title"\n'
            'flakiness_name = "native-name"\n'
        ),
    )
    assert json.get("title") == "Native TOML Title"
    assert json["category"] == "native-name"


def test_env_overrides_ini(pytester, monkeypatch):
    """Test that the env variable wins over the ini file (CLI > env > ini > default)."""
    monkeypatch.setenv("FLAKINESS_TITLE", "Title From Env")
    json = generate_json(
        pytester,
        """
        def test_dummy():
            assert True
    """,
        ini="[pytest]\nflakiness_title = Title From Ini\n",
    )
    assert json.get("title") == "Title From Env"


def test_cli_overrides_ini(pytester, monkeypatch):
    """Test that the CLI flag wins over the ini file (CLI > env > ini > default)."""
    monkeypatch.delenv("FLAKINESS_TITLE", raising=False)
    json = generate_json(
        pytester,
        """
        def test_dummy():
            assert True
    """,
        extra_args=["--flakiness-title=Title From CLI"],
        ini="[pytest]\nflakiness_title = Title From Ini\n",
    )
    assert json.get("title") == "Title From CLI"


def test_disable_upload_from_ini(pytester, monkeypatch):
    """The boolean flakiness_disable_upload option is honored from an ini file.

    Whether the report was uploaded is not observable from the JSON report, so
    this checks the resolved value directly. Also covers env > ini for booleans:
    a 'false' env variable overrides an ini 'true'."""
    monkeypatch.delenv("FLAKINESS_DISABLE_UPLOAD", raising=False)
    pytester.makeini("[pytest]\nflakiness_disable_upload = true\n")
    config = pytester.parseconfigure()
    assert resolve(config, "flakiness_disable_upload") is True

    monkeypatch.setenv("FLAKINESS_DISABLE_UPLOAD", "false")
    assert resolve(config, "flakiness_disable_upload") is False
