"""The notebook kit: how a campaign authors, guards and executes an exhibit.

One kit for every campaign, because each guard here was paid for by an incident
and a copy that drifts is a guard that stops holding (the CO-oxidation campaign
carried it as `examples/_notebook_kit.py` until it became this module on
2026-09-09). What lives here: the cell accumulator, the pre-flight refusals
(undefined names, structural damage, an uncommitted toolchain, a stale
fingerprint index) and the author/execute/write cycle that stages through a temp
file and refuses to publish an exhibit whose toolchain moved underneath it.

What does NOT live here: any science. A builder owns its cells, its claims and
its target; a campaign's `Session` (its recipe) lives in the campaign.

    from tcat_campaign.notebook import Notebook
    nb = Notebook(__file__, "01_ingest.ipynb", min_cells=15, min_markdown=8)
    nb.md("..."); nb.code("...")
    if __name__ == "__main__":
        nb.main()

THRESHOLDS ARE PER NOTEBOOK. `min_cells`, `min_markdown` and `max_code_run` are
properties of a particular document and do not transfer: one campaign measured
eleven legitimately-adjacent markdown pairs in one notebook and nineteen in
another, and an "obviously right" adjacency rule would have refused both. A
census floor left behind a grown document is a guard that has quietly switched
itself off, so a campaign's tests should assert each floor sits AT its
document's current size rather than merely below it.

THE TOOLCHAIN, NOT THE TREE. A campaign's exhibit is produced by installed
tools; the code that mints is theirs. So the dirty check and the mid-run
fingerprint cover every installed `tcat_*` package -- the campaign's own, the
tools, the libraries, both standards -- each scoped to its package directory
in its own repository. A modified notebook elsewhere in a tree refuses nothing;
modified CODE anywhere in the toolchain refuses everything.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import tempfile
from pathlib import Path

#: Longest run of consecutive code cells the document may contain. Four occur
#: legitimately (a section whose steps each carry their own comment header);
#: more than six means a markdown block went missing between them.
MAX_CODE_RUN = 6

#: Shortest a markdown cell may be. An anchor-only cell (`<a id="x"></a>`) is
#: the smallest legitimate one, so this only catches a block reduced to nothing.
MIN_PROSE_CHARS = 20


def _census_problems(cells, min_cells, min_markdown) -> list:
    """Did the document LOSE a block? The crude half, and the necessary one.

    The PSU session's real deletion took one markdown cell out of a run of two
    and left a run of one: normal shape, every shape rule below passes, and the
    only observable change was the COUNT. Elegance does not catch that; counting
    does.
    """
    problems = []
    n_markdown = sum(1 for kind, _s in cells if kind == "markdown")
    if len(cells) < min_cells:
        problems.append(
            f"  {len(cells)} cells, floor is {min_cells} -- a block was removed. "
            "If that was deliberate, lower min_cells in the same edit.")
    if n_markdown < min_markdown:
        problems.append(
            f"  {n_markdown} markdown cells, floor is {min_markdown} -- "
            "prose was removed. If deliberate, lower min_markdown in the "
            "same edit.")
    return problems


def _shape_problems(cells, max_code_run=MAX_CODE_RUN) -> list:
    """Did a cell of the OPPOSITE kind go missing, or collapse to nothing?

    A long code run is what a deleted markdown cell leaves behind; an empty or
    stub cell is what a truncated replacement leaves.

    NO "adjacent markdown" RULE, and its absence is measured rather than an
    oversight. It was written first, on the reasoning that two markdown cells in
    a row is what a deleted code cell leaves behind, and this document has
    ELEVEN legitimate adjacent pairs plus one triple -- its sections run heading
    cell, then prose cell. The rule would have refused a healthy notebook on
    every section. The PSU notebook has nineteen such pairs for the same reason.

    That is the general lesson and it cost a wrong rule to learn: these
    thresholds are properties of a particular document and do not transfer
    between them. Measure each one against the real thing before trusting it,
    including the ones that sound obviously right.
    """
    problems = []
    run = 0
    for index, (kind, source) in enumerate(cells):
        body = source.strip()
        if not body:
            problems.append(f"  cell {index} ({kind}) is empty")
        if kind == "markdown":
            if len(body) < MIN_PROSE_CHARS:
                problems.append(
                    f"  cell {index} is markdown but only {len(body)} chars: {body!r}")
            run = 0
        else:
            run += 1
            if run > max_code_run:
                problems.append(
                    f"  {run} consecutive code cells ending at {index} -- a "
                    "markdown block between them was probably deleted")
    return problems


def _refuse_on_structural_damage(cells, min_cells, min_markdown,
                                 max_code_run=MAX_CODE_RUN) -> None:
    """Refuse when the DOCUMENT lost a block, which no claim can detect.

    `claim()` re-checks that every number the prose asserts still matches the
    executed value. It is blind in one direction, and the blindness is total: if
    an edit DELETES a markdown block, every surviving claim still passes and the
    notebook publishes with the measurements and no interpretation. The PSU
    session hit exactly this -- an index-based edit removed a whole prose block,
    the claim guard stayed green, and the page went out carrying numbers nobody
    had explained.

    This file is edited the same way and is exposed to the same failure: several
    prose blocks here were replaced by slicing the builder's own source between
    two anchors, and an anchor that matches one character early takes the
    preceding `md(...)` call with it.

    TWO HALVES, and neither subsumes the other. The census counts; the shape
    rules look for scars. The census catches a deletion that leaves the document
    looking normal, which is the common case and the one that actually happened;
    the shape rules catch a removed cell of the opposite kind, a stub and an
    empty cell, which the census cannot see because the count is unchanged.
    """
    problems = (_census_problems(cells, min_cells, min_markdown)
                + _shape_problems(cells, max_code_run))
    if problems:
        raise SystemExit(
            "REFUSING TO EXECUTE: the authored document is structurally "
            "damaged.\n" + "\n".join(problems) +
            "\n  A claim cannot catch this: deleting prose leaves every "
            "surviving claim passing, so the notebook would publish its "
            "measurements with the interpretation missing."
        )


def _refuse_on_undefined_names(cells) -> None:
    """Refuse to execute if a cell uses a name no earlier cell defines.

    A notebook is one namespace built up in order, and a cell that reaches for
    something defined LATER fails at that cell -- after every expensive cell
    before it has already run. This file has done it three times in one day
    (`tdata`, `mech_irr`, `jnp`), and each cost a multi-hour execution to
    discover something a static pass finds in milliseconds.

    Deliberately conservative: it reports only names that no earlier cell binds
    by any means -- assignment, import, def, class, loop target, with-as,
    except-as, comprehension -- and treats a name bound anywhere in a cell as
    available to that whole cell, so the usual notebook idioms do not trip it.
    False negatives are fine here; false positives would train people to ignore
    it.
    """
    import builtins

    known = set(dir(builtins)) | {"__name__", "__file__", "get_ipython"}
    problems = []
    for index, (kind, source) in enumerate(cells):
        if kind != "code":
            continue
        try:
            tree = ast.parse(source)
        except SyntaxError as exc:                    # reported elsewhere
            raise SystemExit(f"cell {index} does not parse: {exc}")

        bound, used = set(), []
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                (bound.add(node.id) if isinstance(node.ctx, (ast.Store, ast.Del))
                 else used.append((node.id, node.lineno)))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                   ast.ClassDef, ast.Lambda)):
                if not isinstance(node, ast.Lambda):
                    bound.add(node.name)
                if not isinstance(node, ast.ClassDef):
                    # A LAMBDA'S PARAMETERS COUNT TOO. Omitting them was a false
                    # positive on `lambda lbl: ...`, and this checker's own
                    # docstring says why that is the worse failure: a checker
                    # that cries wolf gets switched off, and then it stops
                    # catching the real thing it was written for.
                    a = node.args
                    for arg in (a.posonlyargs + a.args + a.kwonlyargs
                                + ([a.vararg] if a.vararg else [])
                                + ([a.kwarg] if a.kwarg else [])):
                        bound.add(arg.arg)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    bound.add((alias.asname or alias.name).split(".")[0])
            elif isinstance(node, ast.ExceptHandler) and node.name:
                bound.add(node.name)
            elif isinstance(node, ast.Global):
                bound.update(node.names)

        for name, line in used:
            if name not in bound and name not in known:
                problems.append(f"  cell {index}, line {line}: {name!r}")
        known |= bound

    if problems:
        raise SystemExit(
            "REFUSING TO EXECUTE: these cells use names nothing before them "
            "defines.\n" + "\n".join(problems) +
            "\n  Each of these fails only when its cell runs, after everything "
            "before it has been computed. Define them in the cell that needs "
            "them, or move the cell."
        )



# ----------------------------------------------------------------- toolchain


def _repo_of(path: Path):
    for candidate in (path, *path.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def installed_tcat_packages() -> dict[str, Path]:
    """Every importable `tcat_*` package and where its source lives -- the code
    a notebook run can execute. Read from the installed distributions, not from
    any tree, so a campaign sees the toolchain it actually runs."""
    from importlib.metadata import packages_distributions

    from tcat_tool.sdk.identity import package_dir

    out: dict[str, Path] = {}
    for pkg in packages_distributions():
        if pkg.startswith("tcat_"):
            try:
                out[pkg] = package_dir(pkg)
            except LookupError:
                continue
    return dict(sorted(out.items()))


def toolchain_fingerprint(packages: dict[str, Path] | None = None) -> str:
    """A hash of the SOURCE this run will execute against: every installed tcat
    package's normalised digest, combined.

    Guards a failure the dirty check cannot see, because the edit is not yours
    and happens after the check ran. Measured 2026-09-05: a concurrent session
    committed into a shared working copy 30 minutes into a build, and the store
    came out with 30 artifacts under one identity and 1 under another, in one
    notebook's chain, with nothing saying so. Isolation (a worktree per
    session) prevents the fork; this converts a silent fork into a loud refusal.
    """
    from tcat_data.spoke import normalised_source_digest

    h = hashlib.sha256()
    for pkg, where in (packages or installed_tcat_packages()).items():
        digest, _ = normalised_source_digest(where)
        h.update(pkg.encode()); h.update(b"\0"); h.update(digest.encode()); h.update(b"\0")
    return h.hexdigest()[:16]


def refuse_if_toolchain_moved(before: str) -> None:
    """Refuse to publish an exhibit whose toolchain changed mid-run."""
    after = toolchain_fingerprint()
    if after != before:
        raise SystemExit(
            f"REFUSING TO WRITE: the toolchain changed during this run "
            f"({before} -> {after}).\n"
            "  Artifacts minted before and after the change carry different "
            "identities, so this notebook's provenance chain forks in the middle.\n"
            "  Most likely another session edited or committed into a checkout this "
            "run imports. Re-run on a settled toolchain; the executed cells are in "
            "the .failed.ipynb beside the target."
        )


def refuse_if_dirty(here=None) -> None:
    """Refuse to execute while any code the run can execute is uncommitted.

    A tool records `git_sha: dirty` whenever its package has uncommitted changes,
    and PROMOTION.md makes that disqualifying: the code behind the number cannot
    be recovered. A pre-flight refusal rather than a convention, because the
    convention failed three times in one afternoon and the failure is nasty -- an
    edit made anywhere in the toolchain, at any point during a half-hour run,
    stamps only the artifacts minted after it, and nothing says so.

    Scoped to each package's own directory in its own repository: a tracked
    notebook written by a sibling builder refuses nothing. Also refuses a stale
    fingerprint index in any of those repositories, because the identities this
    run mints carry digests nobody could then trace back to a commit. `here` is
    accepted and ignored so older builders that passed their location still run.
    """
    from tcat_data.spoke import check_fingerprint
    from tcat_tool.version import git_sha

    problems: list[str] = []
    for pkg, where in installed_tcat_packages().items():
        repo = _repo_of(where)
        if repo is None:
            continue  # a wheel: nothing there to be dirty, and durable is right
        sha = git_sha(str(repo), paths=(str(where),))
        if sha == "dirty":
            problems.append(f"  {pkg}: uncommitted changes under {where}")
        if (repo / ".tcat-fingerprint.json").exists():
            findings = check_fingerprint(repo)
            if findings:
                problems.append(f"  {pkg}: stale fingerprint index in {repo} -- run "
                                "`tcat-spoke fingerprint .` there and commit it")
    if problems:
        raise SystemExit(
            "REFUSING TO EXECUTE: the toolchain is not committed.\n" + "\n".join(problems) +
            "\n  Every artifact minted now would record git_sha 'dirty' or an untraceable "
            "digest, which disqualifies it. Commit first, and do not edit any of these "
            "while this runs."
        )


# Older builders imported these names from the campaign's kit.
_refuse_if_dirty = refuse_if_dirty
_source_fingerprint = lambda here=None: toolchain_fingerprint()  # noqa: E731
_refuse_if_source_moved = lambda here, before: refuse_if_toolchain_moved(before)  # noqa: E731


def _document(source_cells) -> dict:
    # `out`, not `cells`: the parameter and the accumulator shared a name during
    # the extraction and the accumulator won on line one, producing an empty
    # notebook that still reported the right cell count. Caught by diffing the
    # authored document against the pre-refactor one, which is the only check
    # that would have seen it.
    out = []
    for index, (kind, text) in enumerate(source_cells):
        # A stable, derived id rather than a random one: nbformat requires ids,
        # and a random one would make every regeneration a diff even when
        # nothing changed.
        cell = {"cell_type": kind, "id": f"c{index:02d}", "metadata": {},
                "source": text.splitlines(keepends=True)}
        if kind == "code":
            cell.update({"outputs": [], "execution_count": None})
        out.append(cell)
    return {
        "cells": out,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python",
                           "name": "python3"},
            "language_info": {"name": "python"},
        },
        "nbformat": 4, "nbformat_minor": 5,
    }


class Notebook:
    """One notebook's cells, and the guarded author/execute/write cycle.

    The census floors are constructor arguments rather than module constants
    because they are properties of a particular document — see the module
    docstring for why that is load-bearing rather than fussy.
    """

    def __init__(self, builder_file, target_name, *, min_cells=0,
                 min_markdown=0, max_code_run=MAX_CODE_RUN):
        self.here = Path(builder_file).resolve().parent
        self.target = self.here / target_name
        self.cells: list[tuple[str, str]] = []
        self.min_cells = min_cells
        self.min_markdown = min_markdown
        self.max_code_run = max_code_run

    def md(self, text: str) -> None:
        self.cells.append(("markdown", text.strip("\n")))

    def code(self, text: str) -> None:
        self.cells.append(("code", text.strip("\n")))

    def check(self) -> None:
        """Every STATIC refusal, in the order a reader would want them.

        Runs on the authoring path too, deliberately: leaving these behind the
        `--no-execute` return made that path check nothing and silently made two
        tests vacuous, which is fragile point 27 in the file that documents it.
        """
        _refuse_on_undefined_names(self.cells)
        _refuse_on_structural_damage(self.cells, self.min_cells,
                                     self.min_markdown, self.max_code_run)

    def main(self, argv=None) -> None:
        parser = argparse.ArgumentParser(description="build one notebook")
        # Not /tmp: shared between users on a cluster, and a store is written
        # to by whatever the notebook runs.
        parser.add_argument("--store", default=os.environ.get("TCAT_STORE")
                            or str(Path.home() / "tcat-stores" / "notebook"))
        parser.add_argument("--no-execute", action="store_true")
        parser.add_argument("--timeout", type=int, default=7200)
        args = parser.parse_args(argv)

        document = json.dumps(_document(self.cells), indent=1) + "\n"
        print(f"authored {self.target.name} ({len(self.cells)} cells, "
              f"{sum(len(t) for _, t in self.cells)} chars of source)")

        if args.no_execute:
            # NOT to the target. The committed notebook is the EXECUTED
            # artifact, and an un-executed document written over it is
            # indistinguishable from a killed build; `git add -A` then commits
            # an empty notebook over a good exhibit (fragile 30, incident
            # 7807f03).
            self.check()
            draft = self.target.with_suffix(".draft.ipynb")
            draft.write_text(document, encoding="utf-8")
            print(f"authored only (not executed) -> {draft.name}")
            return

        self.check()
        refuse_if_dirty()
        before = toolchain_fingerprint()
        print(f"toolchain fingerprint at start: {before}")

        import nbformat
        from nbclient import NotebookClient

        os.environ["TCAT_STORE"] = args.store
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp) / self.target.name
            staging.write_text(document, encoding="utf-8")
            nb = nbformat.read(staging, as_version=4)
            try:
                NotebookClient(nb, timeout=args.timeout, kernel_name="python3",
                               resources={"metadata": {"path": str(self.here)}}
                               ).execute()
            except Exception:
                broken = self.target.with_suffix(".failed.ipynb")
                nbformat.write(nb, str(broken))
                print(f"execution FAILED; partial outputs -> {broken.name}")
                raise
            nbformat.write(nb, staging)
            refuse_if_toolchain_moved(before)
            self.target.write_text(staging.read_text(encoding="utf-8"),
                                   encoding="utf-8")
        print(f"executed and wrote outputs into {self.target.name} "
              f"(toolchain fingerprint {before}, unchanged)")
