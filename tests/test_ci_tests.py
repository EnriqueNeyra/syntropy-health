"""scripts/ci_tests.py: in CI, a test that fails runs once more on its own before the job fails, and is never hidden."""
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "ci_tests.py"

TESTS = '''
import os, pathlib, pytest

@pytest.mark.parametrize("n", range(8))
def test_fine(n):
    pass

def test_fails_the_first_time():
    seen = pathlib.Path("seen")
    if not seen.exists():
        seen.touch()
        assert False, "a slow machine"

@pytest.mark.parametrize("n", range(int(os.environ.get("BROKEN", "0"))))
def test_broken(n):
    assert False
'''


def run(tmp_path: Path, *args: str, broken: int = 0) -> tuple[int, str, str]:
    (tmp_path / "pyproject.toml").write_text('[tool.pytest.ini_options]\ntestpaths = ["tests"]\n')
    (tmp_path / "tests").mkdir(exist_ok=True)
    (tmp_path / "tests" / "test_some.py").write_text(TESTS)
    summary = tmp_path / "summary.md"
    # Without this run's own pytest and coverage settings, which a pytest started inside it would take up.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "COV_CORE_"))}
    env.update(GITHUB_STEP_SUMMARY=str(summary), BROKEN=str(broken))
    done = subprocess.run([sys.executable, str(SCRIPT), "-q", *args, "tests"], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=120)
    return done.returncode, done.stdout, summary.read_text() if summary.exists() else ""


def test_a_test_that_passes_on_its_own_the_second_time_is_a_warning(tmp_path):
    code, out, summary = run(tmp_path, "-n", "2")      # side by side, as CI runs them
    assert code == 0, out
    assert "::warning title=A test failed once::tests/test_some.py::test_fails_the_first_time failed, then passed" in out
    assert "- `tests/test_some.py::test_fails_the_first_time`" in summary
    assert "slowest 25 durations" in out


def test_a_test_that_fails_again_fails_the_job(tmp_path):
    code, out, summary = run(tmp_path, broken=1)
    assert code == 1 and "::error::Failed again when run on their own." in out
    assert "::warning" not in out and summary == ""


def test_many_failing_at_once_arent_run_again(tmp_path):
    code, out, _ = run(tmp_path, broken=5)      # with the one that fails the first time, six
    assert code == 1 and "again" not in out


def test_a_pass_or_pytests_own_error_is_left_as_it_is(tmp_path):
    (tmp_path / "seen").touch()
    assert run(tmp_path)[0] == 0
    code, out, _ = run(tmp_path, "--no-such-option")
    assert code == 4 and "again" not in out
