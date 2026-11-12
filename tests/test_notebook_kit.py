"""The kit's guards, each checked both ways: it passes the healthy case and refuses
the exact violation that once cost a run."""
from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tcat_campaign import notebook as kit

PROSE = "## A heading\n\nEnough prose to pass the minimum length rule."


def test_a_cell_using_a_later_cells_name_is_refused():
    with pytest.raises(SystemExit, match="tdata"):
        kit._refuse_on_undefined_names([("code", "print(tdata)"), ("code", "import numpy as tdata")])


def test_names_bound_by_comprehensions_functions_and_lambdas_do_not_trip_it():
    kit._refuse_on_undefined_names([("code", textwrap.dedent("""
        rows = [x for x in range(3)]
        def f(a, *rest, k=1, **kw): return a
        g = lambda lbl: lbl + 1
        pairs = sorted(rows, key=lambda item: item)
        with open(__file__) as fh: pass
        try: pass
        except Exception as exc: pass
        print(rows, f, g, pairs, fh, exc)
    """))])


def test_the_census_and_shape_guards_name_what_went_missing():
    cells = [("markdown", PROSE), ("code", "x = 1")] * 3
    assert kit._census_problems(cells, min_cells=6, min_markdown=3) == []
    assert any("a block was removed" in p for p in kit._census_problems(cells[:-1], 6, 3))
    assert any("is empty" in p for p in kit._shape_problems([("markdown", PROSE), ("code", "  ")]))
    assert any("only" in p for p in kit._shape_problems([("markdown", "## h")]))
    long_run = [("markdown", PROSE)] + [("code", "x = 1")] * 7
    assert any("consecutive code cells" in p for p in kit._shape_problems(long_run))


def _builder(tmp_path: Path, target="exhibit.ipynb") -> Path:
    b = tmp_path / "build_exhibit.py"
    b.write_text(textwrap.dedent(f"""
        from tcat_campaign.notebook import Notebook
        nb = Notebook(__file__, "{target}", min_cells=2, min_markdown=1)
        nb.md({PROSE!r})
        nb.code("x = 1\\nprint(x)")
        if __name__ == "__main__":
            nb.main()
    """))
    return b


def test_authoring_without_executing_writes_a_draft_and_never_the_exhibit(tmp_path):
    """The destructive path, proven harmless where it could do no harm."""
    b = _builder(tmp_path)
    (tmp_path / "exhibit.ipynb").write_text("SENTINEL")
    done = subprocess.run([sys.executable, str(b), "--no-execute"], capture_output=True, text=True, cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "exhibit.ipynb").read_text() == "SENTINEL"
    draft = json.loads((tmp_path / "exhibit.draft.ipynb").read_text())
    assert [c["cell_type"] for c in draft["cells"]] == ["markdown", "code"]


def test_the_authoring_path_actually_runs_the_static_guards(tmp_path):
    """A refusal on --no-execute, or every test driving that flag is vacuous."""
    b = tmp_path / "build_bad.py"
    b.write_text(textwrap.dedent(f"""
        from tcat_campaign.notebook import Notebook
        nb = Notebook(__file__, "bad.ipynb", min_cells=2, min_markdown=1)
        nb.md({PROSE!r})
        nb.code("print(undefined_later)")
        nb.main()
    """))
    done = subprocess.run([sys.executable, str(b), "--no-execute"], capture_output=True, text=True, cwd=tmp_path)
    assert done.returncode != 0 and "undefined_later" in done.stderr
    assert not (tmp_path / "bad.draft.ipynb").exists()


def test_the_check_runs_before_the_early_return_in_the_source():
    """Asserted on ORDER because the vacuity is invisible from outside: a builder that
    checks nothing and one that passes every check both exit 0."""
    text = Path(kit.__file__).read_text()
    early = text.index('print(f"authored only (not executed) -> {draft.name}")')
    assert text.rindex("self.check()", 0, early) < early


def _fake_package(root: Path, body: str = "x = 1\n") -> Path:
    pkg = root / "src" / "tcat_fake"; pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text('__version__ = "0.1.0"\n')
    (pkg / "science.py").write_text(body)
    return pkg


def test_the_toolchain_fingerprint_moves_on_code_and_not_on_prose(tmp_path):
    pkg = _fake_package(tmp_path)
    before = kit.toolchain_fingerprint({"tcat_fake": pkg})
    (pkg / "science.py").write_text("# a comment\nx = 1\n")
    assert kit.toolchain_fingerprint({"tcat_fake": pkg}) == before
    (pkg / "science.py").write_text("x = 2\n")
    assert kit.toolchain_fingerprint({"tcat_fake": pkg}) != before


def test_an_uncommitted_package_in_the_toolchain_refuses_the_run(tmp_path, monkeypatch):
    pkg = _fake_package(tmp_path)
    git = lambda *a: subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "x")
    monkeypatch.setattr(kit, "installed_tcat_packages", lambda: {"tcat_fake": pkg})
    from tcat_tool.version import git_sha
    git_sha.cache_clear()
    kit.refuse_if_dirty()                       # committed: runs
    (pkg / "science.py").write_text("x = 3\n")
    git_sha.cache_clear()
    with pytest.raises(SystemExit, match="tcat_fake"):
        kit.refuse_if_dirty()                   # edited: refused
    (tmp_path / "notes.md").write_text("a modified non-code file")
    (pkg / "science.py").write_text("x = 1\n")
    git_sha.cache_clear()
    kit.refuse_if_dirty()                       # dirt outside the package: not the code


def test_the_kit_carries_one_name_per_guard_and_no_legacy_aliases():
    """The underscore aliases older builders imported, and a `here` argument that
    was accepted and ignored, made two spellings of each guard; a builder reading
    the ignored argument could believe it scoped the check."""
    import inspect

    for legacy in ("_refuse_if_dirty", "_source_fingerprint", "_refuse_if_source_moved"):
        assert not hasattr(kit, legacy), legacy
    assert list(inspect.signature(kit.refuse_if_dirty).parameters) == []
