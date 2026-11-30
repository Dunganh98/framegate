"""Python adapter mutation testing: mutmut result parsing (real mutmut 3.8 output), survivors,
the WSL venv requirements, runner selection and NOT MEASURED paths, and the standalone runner script
driven by a fake `mutmut` module (no fork needed, so it runs on Windows too). The real mutmut
through WSL is in test_python_mutation_e2e.py (slow)."""

from __future__ import annotations

import json
import os
import pathlib
import sys

import pytest

from conftest import git, init_git
from framegate.adapters import mutmut_runner, wsl
from framegate.adapters.base import NOT_MEASURED, TestScope
from framegate.adapters.python import (
    PythonAdapter,
    collect_requirements,
    mutmut_functions,
    tally_mutmut,
    translate_drive_paths,
    write_survivors,
)
from framegate.config import ConfigError, parse_config

# captured from `python -m mutmut results --all true` (mutmut 3.8.1, WSL Ubuntu, demo fixture)
REAL_RESULTS = """\
    demo.x_add__mutmut_1: killed
    demo.x_add__mutmut_2: killed
    demo.x_add__mutmut_3: killed
    demo.x_add__mutmut_4: killed
    demo.x_add__mutmut_5: survived
    demo.x_add__mutmut_6: killed
    demo.x_add__mutmut_7: killed
"""
# captured from `python -m mutmut show demo.x_add__mutmut_5`
REAL_SHOW = """\
# demo.x_add__mutmut_5: survived
--- src/demo/__init__.py
+++ src/demo/__init__.py
@@ -1,5 +1,5 @@
 def add(a: int, b: int) -> int:
     \"\"\"Add two integers.\"\"\"
     if not isinstance(a, int) or not isinstance(b, int):
-        raise TypeError("ints only")
+        raise TypeError("XXints onlyXX")
     return a + b
"""


def adapter(root: pathlib.Path, data: dict | None = None) -> PythonAdapter:
    return PythonAdapter(parse_config(root, data or {}))


# ---------- parsing ----------
def test_tally_real_output() -> None:
    t = tally_mutmut(REAL_RESULTS, ["demo"])
    assert (t.detected, t.total) == (6, 7) and round(t.score, 1) == 85.7
    assert t.survivors == [("demo.x_add__mutmut_5", "survived")]


def test_tally_filters_modules_and_statuses() -> None:
    results = (
        REAL_RESULTS
        + "    demo.sub.x_f__mutmut_1: survived\n"  # another module
        + "    other.x_g__mutmut_1: survived\n"
        + "    demo.xǁCalcǁadd__mutmut_1: timeout\n"  # method, timeout = detected
        + "    demo.xǁCalcǁadd__mutmut_2: no tests\n"
        + "    demo.x_h__mutmut_1: not checked\n"
        + "    demo.x_h__mutmut_2: skipped\n"
        + "garbage line\n"
    )
    t = tally_mutmut(results, ["demo"])
    assert (t.detected, t.total, t.unchecked) == (7, 9, 2)
    assert ("demo.xǁCalcǁadd__mutmut_2", "no tests") in t.survivors
    assert all(not n.startswith(("demo.sub.", "other.")) for n, _ in t.survivors)
    assert tally_mutmut(results, ["demo.sub"]).survivors == [("demo.sub.x_f__mutmut_1", "survived")]
    assert tally_mutmut("", ["demo"]).score == 100.0
    t = tally_mutmut(results, [], ["demo.xǁCalcǁadd", "demo.x_h"])
    assert (t.detected, t.total, t.unchecked) == (1, 2, 2)
    assert tally_mutmut(results, [], ["demo.x_ad"]).total == 0  # a name, not a prefix


SOURCE = """\
import functools

LIMIT = 3


def old(a):
    return a


@functools.cache
def changed(a):
    return a + 1


class Calc:
    def keep(self):
        return 1

    @property
    def value(self):
        return 2
"""


def test_mutmut_functions_of_changed_lines() -> None:
    assert mutmut_functions("pkg.m", SOURCE, {10, 21}) == ["pkg.m.x_changed", "pkg.m.xǁCalcǁvalue"]
    assert mutmut_functions("pkg.m", SOURCE, {7, 17}) == ["pkg.m.x_old", "pkg.m.xǁCalcǁkeep"]
    assert mutmut_functions("pkg.m", SOURCE, {3, 4}) == []  # module level only


def test_mutmut_targets(tmp_path: pathlib.Path) -> None:
    init_git(tmp_path)
    (tmp_path / "src" / "pkg").mkdir(parents=True)
    (tmp_path / "src" / "pkg" / "m.py").write_text(SOURCE, encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "tag", "base")
    (tmp_path / "src" / "pkg" / "m.py").write_text(SOURCE.replace("+ 1", "+ 2"), encoding="utf-8")
    (tmp_path / "src" / "pkg" / "new.py").write_text("def f():\n    pass\n", encoding="utf-8")
    a = adapter(tmp_path)
    targets = a._mutmut_targets("base", ["src/pkg/m.py", "src/pkg/new.py"])
    assert targets == (["pkg.new"], ["pkg.m.x_changed"])
    (tmp_path / "src" / "pkg" / "m.py").write_text(SOURCE.replace("3", "4"), encoding="utf-8")
    assert a.mutation_check("f", "base", ["src/pkg/m.py"]).output == (
        "No changed functions to mutate."
    )


def test_write_survivors(tmp_path: pathlib.Path) -> None:
    out = tmp_path / "f" / "mutation_survivors.md"
    t = tally_mutmut(REAL_RESULTS + "    demo.x_h__mutmut_1: not checked\n", ["demo"])
    write_survivors(out, t, {"demo.x_add__mutmut_5": REAL_SHOW})
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# Mutation survivors")
    assert "## `demo.x_add__mutmut_5`: survived" in text
    assert '+        raise TypeError("XXints onlyXX")' in text and "```diff" in text
    assert "# demo.x_add__mutmut_5: survived" not in text  # mutmut's header line dropped
    assert "1 mutant(s) skipped or not checked" in text
    write_survivors(out, tally_mutmut("", ["demo"]), {})
    assert "None." in out.read_text(encoding="utf-8")


# ---------- WSL venv requirements ----------
def test_collect_requirements(tmp_path: pathlib.Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        """
[project]
name = "My_Pkg"
dependencies = ["attrs>=23"]
[project.optional-dependencies]
fast = ["orjson"]
[dependency-groups]
dev = ["pytest>=8", "hypothesis", {include-group = "lint"}, "my-pkg[fast]"]
lint = ["ruff"]
[tool.uv]
dev-dependencies = ["attrs>=23", "mypy"]
""",
        encoding="utf-8",
    )
    (tmp_path / "requirements-dev.txt").write_text("coverage\n", encoding="utf-8")
    reqs, files = collect_requirements(tmp_path)
    assert reqs == ["attrs>=23", "orjson", "pytest>=8", "hypothesis", "ruff", "mypy"]
    assert [f.name for f in files] == ["requirements-dev.txt"]
    assert collect_requirements(tmp_path / "nothing") == ([], [])


def test_translate_drive_paths() -> None:
    def w(p: pathlib.Path) -> str:
        return wsl.fallback_path(p)

    assert translate_drive_paths("lib @ file:///D:/x/lib", w) == "lib @ file:///mnt/d/x/lib"
    assert translate_drive_paths("C:\\work\\pkg", w) == "/mnt/c/work/pkg"
    assert translate_drive_paths("pytest>=8; python_version < '4'", w) == (
        "pytest>=8; python_version < '4'"
    )
    assert wsl.fallback_path("D:\\Me\\Projects") == "/mnt/d/Me/Projects"
    assert wsl.fallback_path("/already/posix") == "/already/posix"


def test_wsl_requirements_and_stamp(tmp_path: pathlib.Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "x"\ndependencies = ["framegate==0.1.0", "attrs"]\n', encoding="utf-8"
    )
    a = adapter(tmp_path)
    reqs, files, stamp = a._wsl_requirements(lambda p: wsl.fallback_path(p))
    assert "attrs" in reqs and "mutmut>=3" in reqs and "pytest" in reqs
    assert "framegate==0.1.0" not in reqs  # replaced by this source tree (tests run from one)
    checkout = pathlib.Path(__file__).resolve().parents[1].name  # whatever the clone is called
    assert any(r.startswith("/mnt/") and r.endswith(f"/{checkout}/pytest-plugin") for r in reqs)
    assert files == []
    _, _, same = a._wsl_requirements(lambda p: wsl.fallback_path(p))
    assert same == stamp
    (tmp_path / "uv.lock").write_text("lock", encoding="utf-8")
    assert a._wsl_requirements(lambda p: wsl.fallback_path(p))[2] != stamp  # lock change


# ---------- runner selection / NOT MEASURED ----------
def test_mutation_runner_config(tmp_path: pathlib.Path) -> None:
    assert adapter(tmp_path).mutation_runner() == ("wsl" if os.name == "nt" else "native")
    for value in ("native", "wsl"):
        assert adapter(tmp_path, {"gates": {"mutation_runner": value}}).mutation_runner() == value
    with pytest.raises(ConfigError, match="mutation_runner"):
        parse_config(tmp_path, {"gates": {"mutation_runner": "docker"}})
    cfg = parse_config(tmp_path, {"env": {"wsl_distro": "Ubuntu"}})
    assert cfg.wsl_distro == "Ubuntu"
    assert "mutants/" in adapter(tmp_path).gitignore_entries()


def test_wsl_unavailable_is_not_measured(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(wsl, "wsl_exe", lambda: None)
    a = adapter(tmp_path, {"gates": {"mutation_runner": "wsl"}})
    res = a.mutation_check("f", "t", ["src/demo/__init__.py"])
    assert res.status == NOT_MEASURED
    assert "via WSL is unavailable: wsl.exe not found" in res.summary
    assert "Fix: install WSL with a distribution that has Python" in res.summary
    assert a.mutation_check("f", "t", ["README.md"]).status == "PASS"  # nothing to mutate


@pytest.mark.skipif(os.name != "nt", reason="native Windows only")
def test_native_windows_is_not_measured(tmp_path: pathlib.Path) -> None:
    a = adapter(tmp_path, {"gates": {"mutation_runner": "native"}})
    res = a.mutation_check("f", "t", ["src/demo/__init__.py"])
    assert res.status == NOT_MEASURED
    assert res.summary == (
        "mutmut does not run on native Windows. Fix: set [gates] mutation_runner = "
        '"auto" (it then runs through WSL)'
    )


@pytest.mark.skipif(os.name == "nt", reason="on Windows the native runner stops earlier")
def test_missing_mutmut_is_not_measured(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = adapter(tmp_path, {"gates": {"mutation_runner": "native"}})
    monkeypatch.setattr(a, "_has_module", lambda module: False)
    res = a.mutation_check("f", "t", ["src/demo/__init__.py"])
    assert res.status == NOT_MEASURED and res.summary.startswith("mutmut is not installed for ")
    assert "Fix: add mutmut to the project's dev dependencies" in res.summary


# ---------- runner script with a fake mutmut ----------
FAKE_MUTMUT = """\
import os, sys
cmd = sys.argv[1]
if cmd == "run":
    os.makedirs("mutants/src", exist_ok=True)
    with open("run_args.txt", "w") as fh:
        fh.write(" ".join(sys.argv[2:]))
    with open("addopts.txt", "w") as fh:
        fh.write(os.environ.get("PYTEST_ADDOPTS", ""))
    if os.path.exists("setup.cfg"):
        with open("setup.cfg") as src, open("setup_seen.txt", "w") as fh:
            fh.write(src.read())
    print("\\r⠋ 0/7\\r⠼ 7/7  🎉 6 🙁 1\\n108.40 mutations/second")
    sys.exit(int(os.environ.get("FAKE_MUTMUT_RC", "0")))
elif cmd == "results":
    print(os.environ["FAKE_MUTMUT_RESULTS"])
elif cmd == "show":
    print("# " + sys.argv[2] + ": survived\\n--- a.py\\n+++ a.py\\n-x\\n+y")
"""


@pytest.fixture
def fake_mutmut(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> pathlib.Path:
    pkg = tmp_path / "fakepath" / "mutmut"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__main__.py").write_text(FAKE_MUTMUT, encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "fakepath"))
    monkeypatch.setenv("PYTHONIOENCODING", "utf-8")
    monkeypatch.setenv("FAKE_MUTMUT_RESULTS", REAL_RESULTS)
    root = tmp_path / "repo"
    root.mkdir()
    return root


def run_fake(
    a: PythonAdapter,
    modules: list[str],
    scope: TestScope | None = None,
    functions: tuple[str, ...] = (),
) -> tuple[str, str, str]:
    work = a._mutmut_dir()
    spec = a._mutmut_spec(modules, str(a.root), str(work / "result.json"), scope, functions)
    (work / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
    cmd = [sys.executable, str(work / "runner.py"), str(work / "spec.json")]
    res = a._mutmut_finish("f", modules, cmd, "native", functions=functions)
    return res.status, res.output, res.summary


def test_runner_script_flow(fake_mutmut: pathlib.Path) -> None:
    a = adapter(fake_mutmut, {"gates": {"mutation_score": 80}})
    status, output, summary = run_fake(a, ["demo"])
    assert status == "PASS", output
    assert output.startswith("Mutation score 85.7% (6/7 killed) in module demo, threshold 80% (")
    assert summary == output
    assert (fake_mutmut / "run_args.txt").read_text(encoding="utf-8") == "demo.x*"
    assert not (fake_mutmut / "mutants").exists()  # cleaned after the run
    survivors = (fake_mutmut / "out/f/mutation_survivors.md").read_text(encoding="utf-8")
    assert "demo.x_add__mutmut_5" in survivors and "+y" in survivors
    result = json.loads((fake_mutmut / "out/.mutmut/result.json").read_text(encoding="utf-8"))
    assert "7/7" in result["run_output"] and "\r" not in result["run_output"]
    assert list(result["shows"]) == ["demo.x_add__mutmut_5"]

    a90 = adapter(fake_mutmut, {"gates": {"mutation_score": 90}})
    assert run_fake(a90, ["demo"])[0] == "FAIL"
    assert run_fake(a, ["other"])[1] == "No mutants generated for the changed files."

    output = run_fake(a, [], functions=("demo.x_add",))[1]
    assert output.startswith(
        "Mutation score 85.7% (6/7 killed) in the 1 function this task changed"
    )
    assert (fake_mutmut / "run_args.txt").read_text(encoding="utf-8") == "demo.x_add*"
    assert "demo.x_add__mutmut_5" in (fake_mutmut / "out/f/mutation_survivors.md").read_text(
        encoding="utf-8"
    )
    assert (
        run_fake(a, [], functions=("demo.x_sub",))[1]
        == "No mutants generated for the changed files."
    )


def test_mutmut_is_told_the_source_folders(fake_mutmut: pathlib.Path) -> None:
    """Seen live: packages at the root (no src/), and mutmut found nothing to mutate."""
    own = "[flake8]\nx = 1\n"
    (fake_mutmut / "setup.cfg").write_text(own, encoding="utf-8")
    a = adapter(fake_mutmut, {"paths": {"src": ["orchestrator", "platform"]}})
    mods = a._mutmut_modules(["orchestrator/a/b.py", "src/demo/x.py"])
    assert mods == ["demo.x", "orchestrator.a.b"]  # as mutmut names them
    run_fake(a, ["orchestrator.a.b"])
    seen = (fake_mutmut / "setup_seen.txt").read_text(encoding="utf-8")
    assert "[mutmut]\nsource_paths =\n    orchestrator\n    platform\n" in seen
    assert (fake_mutmut / "setup.cfg").read_text(encoding="utf-8") == own  # put back


def test_the_tests_find_the_repository_files_they_read(fake_mutmut: pathlib.Path) -> None:
    """Seen live: a test read docs/x.md, and mutmut's folder holds only the sources and tests."""
    root = fake_mutmut
    for rel in ("docs/x.md", "src/demo.py", "tests/test_demo.py"):
        (root / rel).parent.mkdir(exist_ok=True)
        (root / rel).write_text("x", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", "-A")
    assert adapter(root)._mutmut_also_copy() == ["docs/x.md"]  # mutmut copies the others
    spec = {"project": str(root), "also_copy": ["docs/x.md"], "keep_mutants": True}
    mutmut_runner.run_mutmut(spec, sys.executable)
    assert (root / "mutants/docs/x.md").is_file()


def test_runner_script_failures(fake_mutmut: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    a = adapter(fake_mutmut)
    monkeypatch.setenv("FAKE_MUTMUT_RC", "1")
    status, output, _ = run_fake(a, ["demo"])
    assert status == "FAIL" and "mutmut run failed (native)" in output
    # the runner can't even start
    res = a._mutmut_finish("f", ["demo"], [sys.executable, "-c", "raise SystemExit(3)"], "WSL")
    assert res.status == "FAIL" and "mutmut runner (WSL) failed (exit 3)" in res.output


def test_runner_setup_failure_is_not_measured(fake_mutmut: pathlib.Path) -> None:
    a = adapter(fake_mutmut)
    result = fake_mutmut / "out/.mutmut/result.json"
    data = {
        "ok": False,
        "error": "could not create the mutmut venv",
        "hint": "HINT",
        "setup_log": "x",
    }
    code = f"open({str(result)!r}, 'w').write({json.dumps(json.dumps(data))})"
    a._mutmut_dir()
    res = a._mutmut_finish("f", ["demo"], [sys.executable, "-c", code], "WSL")
    assert res.status == NOT_MEASURED and res.output == "x"  # the setup log
    assert res.summary == "could not create the mutmut venv (WSL). Fix: HINT"


def test_runner_reuses_stamped_venv(tmp_path: pathlib.Path) -> None:
    venv = tmp_path / "venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "bin" / "python").write_text("", encoding="utf-8")
    (venv / mutmut_runner.STAMP_FILE).write_text("abc", encoding="utf-8")
    ok, reused, log = mutmut_runner.ensure_venv({"venv": str(venv), "stamp": "abc"})
    assert ok and reused and "reusing" in log
    assert "uv" in mutmut_runner.INSTALL_HINT


TOY = """\
import logging

logger = logging.getLogger(__name__)


def add(a, b,
        c=0):
    logger.info("adding %s and %s",
                a, b)
    if a > 10:
        print("big", a)
    return a + b + c


class Box:
    log = logger

    def size(self, n):
        self.log.debug("size %d", n)
        return n * 2
"""
#: mutmut's copy of TOY (mutants/src/toy.py), cut down to four mutants
MUTANTS = """\
def add(a, b,
        c=0):
    return a + b + c


def x_add__mutmut_orig(a, b,
        c=0):
    logger.info("adding %s and %s",
                a, b)
    if a > 10:
        print("big", a)
    return a + b + c


def x_add__mutmut_1(a, b,
        c=1):
    logger.info("adding %s and %s",
                a, b)
    if a > 10:
        print("big", a)
    return a + b + c


def x_add__mutmut_2(a, b,
        c=0):
    logger.info(a, b)
    if a > 10:
        print("big", a)
    return a + b + c


def x_add__mutmut_3(a, b,
        c=0):
    logger.info("adding %s and %s",
                a, b)
    if a > 10:
        print("big", a)
    return a - b + c


class Box:
    def xǁBoxǁsize__mutmut_orig(self, n):
        self.log.debug("size %d", n)
        return n * 2

    def xǁBoxǁsize__mutmut_1(self, n):
        self.log.debug("size %d", None)
        return n * 2
"""


def test_only_mutants_on_the_tasks_lines_outside_logging_calls_are_scored(
    tmp_path: pathlib.Path,
) -> None:
    """Seen live: 77.6% (< 80%) in three touched functions, most survivors log texts."""
    from framegate.adapters.python import mutmut_line_scopes

    scopes = mutmut_line_scopes(TOY, {12, 19, 20})  # `return a + b + c` and Box.size's body
    assert scopes == {
        "x_add": {"changed": [6], "logging": [2, 3, 5]},
        "xǁBoxǁsize": {"changed": [1, 2], "logging": [1]},
    }
    assert mutmut_line_scopes(TOY, None)["x_add"]["changed"] is None  # an untracked file: all
    assert mutmut_runner.mutant_lines(MUTANTS) == {
        "x_add__mutmut_1": [1],
        "x_add__mutmut_2": [2, 3],
        "x_add__mutmut_3": [6],
        "xǁBoxǁsize__mutmut_1": [1],
    }
    (tmp_path / "src").mkdir()
    (tmp_path / "src/toy.py").write_text(MUTANTS, encoding="utf-8")
    spec = {"toy": {"file": "src/toy.py", "functions": scopes}, "gone": {"file": "src/no.py"}}
    left = mutmut_runner.left_out(spec, str(tmp_path))
    assert left == {
        "toy.x_add__mutmut_1": "unchanged",
        "toy.x_add__mutmut_2": "logging",
        "toy.xǁBoxǁsize__mutmut_1": "logging",
    }
    results = "".join(
        f"    toy.{name}: survived\n" for name in mutmut_runner.mutant_lines(MUTANTS)
    ).replace("mutmut_3: survived", "mutmut_3: killed")
    t = tally_mutmut(results, [], ["toy.x_add", "toy.xǁBoxǁsize"], left)
    assert (t.detected, t.total, t.unchanged, t.logging, t.survivors) == (1, 1, 1, 2, [])


# ---------- hypothesis under the mutation runner ----------
PROPERTY_TEST = """from hypothesis import given, settings, strategies as st


class TestProp:
    @settings(max_examples=5)
    @given(st.integers())
    def test_p(self, x):
        assert x + 0 == x
"""
#: as mutmut does: the tests twice in one process
TWICE = (
    "import sys, pytest; args = ['-q', '-p', 'no:cacheprovider']; "
    "sys.exit(pytest.main(args) or pytest.main(args))"
)


def test_the_runner_loads_its_hypothesis_plugin_for_its_own_runs(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTEST_ADDOPTS", "--req D-R-001")
    monkeypatch.setenv("PYTHONPATH", "elsewhere")
    mutmut_runner.load_hypothesis_plugin(str(tmp_path))
    plugin = tmp_path / f"{mutmut_runner.HYPOTHESIS_PLUGIN}.py"
    assert "differing_executors" in plugin.read_text(encoding="utf-8")
    assert os.environ["PYTEST_ADDOPTS"] == f"--req D-R-001 -p {mutmut_runner.HYPOTHESIS_PLUGIN}"
    assert os.environ["PYTHONPATH"] == str(tmp_path) + os.pathsep + "elsewhere"
    compile(mutmut_runner.HYPOTHESIS_PLUGIN_TEXT, "plugin", "exec")


def test_a_property_test_in_a_class_runs_twice_in_one_process_with_the_plugin(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("hypothesis")
    import subprocess

    project = tmp_path / "project"
    project.mkdir()
    (project / "test_prop.py").write_text(PROPERTY_TEST, encoding="utf-8")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)

    def twice() -> subprocess.CompletedProcess[str]:
        cmd = [sys.executable, "-c", TWICE]
        return subprocess.run(cmd, cwd=project, capture_output=True, text=True, check=False)

    plain = twice()
    assert plain.returncode != 0 and "differing_executors" in plain.stdout  # the problem
    mutmut_runner.load_hypothesis_plugin(str(tmp_path))
    fixed = twice()
    assert fixed.returncode == 0, fixed.stdout
