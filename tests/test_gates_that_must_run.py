"""Gates that used to pass without running.

Each test below failed on the code before 2026-11-12: the gate either did not
look (no store at freeze, no git, an unresolvable base, an unpinned tool, a record
with no digest) and reported nothing, which read as a pass; or it ran something the
record chose. A guard is tested on whether it GATES."""
from __future__ import annotations

import subprocess

import pytest

from tcat_campaign import cli, lifecycle, record as rec

from test_lifecycle import _commit, _git, no_lock  # noqa: F401
from test_record_and_cli import _record, _store_with, campaign  # noqa: F401


# ------------------------------------------------------------------- freeze

def test_freeze_with_a_store_refuses_a_campaign_whose_artifacts_are_off_the_pins(campaign, tmp_path, no_lock, capsys):
    """The notebooks match the pins; the artifact the record names was made by other code."""
    store, _ = _store_with(tmp_path, "0badc0de" + "0" * 56, aid="fit-x-2026-09-09-000000")
    rc = cli.main(["freeze", str(campaign), "--reason", "published", "--store", str(store.root)])
    assert rc == 1
    err = capsys.readouterr().err
    assert "fit-x-2026-09-09-000000: tcat-fit recorded 0.1.0+0badc0de; the campaign pins 0.1.0+deadbeef" in err
    assert not lifecycle.is_frozen(rec.load(campaign)), "a refused freeze writes nothing"


def test_freeze_reads_the_store_from_TCAT_STORE_when_no_flag_is_given(campaign, tmp_path, no_lock, monkeypatch, capsys):
    store, _ = _store_with(tmp_path, "0badc0de" + "0" * 56, aid="fit-x-2026-09-09-000000")
    monkeypatch.setenv("TCAT_STORE", str(store.root))
    assert cli.main(["freeze", str(campaign), "--reason", "published"]) == 1
    assert "the campaign pins 0.1.0+deadbeef" in capsys.readouterr().err


def test_freeze_without_a_store_says_loudly_that_the_artifacts_were_not_audited(campaign, no_lock, monkeypatch, capsys):
    monkeypatch.delenv("TCAT_STORE", raising=False)
    assert cli.main(["freeze", str(campaign), "--reason", "published"]) == 0
    out = capsys.readouterr()
    assert "ARTIFACT REFS NOT RESOLVED" in out.err and "NOT audited" in out.out


# -------------------------------------------------------------- frozen-diff

def test_a_base_that_does_not_resolve_fails_the_frozen_diff(campaign, capsys):
    """A shallow clone has no HEAD^1. Nothing was compared, so nothing may pass."""
    assert cli.main(["frozen-diff", str(campaign)]) == 1, "the fixture's only commit has no parent"
    assert "--base HEAD^1: does not resolve to a commit" in capsys.readouterr().err
    assert lifecycle.frozen_diff_problems(campaign, base="no-such-ref")


def test_a_record_absent_at_the_base_is_a_campaign_that_was_not_frozen_there(campaign):
    _git(campaign, "rm", "-q", "--cached", rec.RECORD); _commit(campaign, "record out")
    _git(campaign, "add", rec.RECORD); _commit(campaign, "record back")
    assert lifecycle.frozen_diff_problems(campaign) == []


# ---------------------------------------------------------- not auditable

def test_an_artifact_from_a_tool_the_campaign_does_not_pin_is_not_auditable(tmp_path):
    store, parent = _store_with(tmp_path, "deadbeef" + "0" * 56, aid="conc-x-2026-09-09-aaa111",
                                tool="tcat-calibrate")
    _store_with(tmp_path, "deadbeef" + "0" * 56, aid="fit-y-2026-09-09-bbb222", inputs=[parent])
    record = _record([{"name": "tcat-fit", "kind": "tool", "version": "0.1.0", "digest": "deadbeef"}])
    record["artifacts"] = [{"ref": "fit-y-2026-09-09-bbb222", "kind": "artifact", "role": "the fit"}]
    problems = rec.store_problems(record, store)
    assert len(problems) == 1 and problems[0].startswith("conc-x-2026-09-09-aaa111: not auditable")
    assert "tcat-calibrate" in problems[0] and "does not pin" in problems[0]


def test_an_artifact_whose_record_carries_no_source_digest_is_not_auditable(tmp_path):
    store, aid = _store_with(tmp_path, None)
    record = _record([{"name": "tcat-fit", "kind": "tool", "version": "0.1.0", "digest": "deadbeef"}])
    record["artifacts"] = [{"ref": aid, "kind": "artifact", "role": "the fit"}]
    problems = rec.store_problems(record, store)
    assert len(problems) == 1 and "not auditable" in problems[0] and "source_digest" in problems[0]


# ---------------------------------------------------------------- notebooks

def test_check_outside_a_git_repository_fails_rather_than_finding_no_notebooks(campaign, capsys):
    import shutil

    shutil.rmtree(campaign / ".git")
    assert cli.main(["check", str(campaign)]) == 1
    err = capsys.readouterr().err
    assert "notebook: `git ls-files` failed" in err and "no committed notebook was checked" in err


def test_a_held_notebook_outside_a_git_repository_is_refused_by_name(campaign):
    import shutil

    shutil.rmtree(campaign / ".git")
    with pytest.raises(lifecycle.LifecycleError, match="git ls-files"):
        lifecycle.hold(campaign, "examples/exhibit.ipynb", "expensive")


# ----------------------------------------------------- what check executes

def test_a_pin_name_that_is_a_path_is_refused_and_never_executed(campaign, capsys):
    """`<name> --version` is run for every tool pin; the record must not choose a file."""
    sentinel = campaign / "RAN"
    script = campaign / "pipeline" / "x"
    script.parent.mkdir()
    script.write_text(f"#!/bin/sh\ntouch {sentinel}\necho 'x 0.1.0+deadbeef'\n"); script.chmod(0o755)
    r = rec.load(campaign)
    r["spokes"].append({"name": "./pipeline/x", "kind": "tool", "version": "0.1.0", "digest": "deadbeef"})
    rec.save(campaign, r)
    assert cli.main(["check", str(campaign)]) == 1
    err = capsys.readouterr().err
    assert "campaign.json: spokes[2].name './pipeline/x' is not a repository or command name" in err
    assert not sentinel.exists(), "a pin name was executed as a path"


def test_a_tool_pin_is_run_at_the_path_shutil_which_resolves(monkeypatch, tmp_path):
    import shutil

    from tcat_tool.sdk import identity

    seen = []
    monkeypatch.setattr(shutil, "which", lambda name: f"/resolved/{name}")
    monkeypatch.setattr(identity, "command_identity", lambda command: seen.append(command) or "0.1.0+deadbeef")
    assert rec.tool_identity("tcat-fit") == "0.1.0+deadbeef"
    assert seen == ["/resolved/tcat-fit"]
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert rec.tool_identity("tcat-fit") is None and seen == ["/resolved/tcat-fit"], "not on PATH: never run"


# ------------------------------------------------- dirty source for the lock

def test_an_untracked_module_under_src_makes_the_tree_dirty_for_the_lock(tmp_path):
    """A new module the package imports ran, and no commit holds it."""
    repo = tmp_path / "tcat-fit"; (repo / "src" / "pkg").mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    (repo / "src" / "pkg" / "m.py").write_text("x = 1\n"); _commit(repo, "code")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    (repo / "src" / "pkg" / "notes.txt").write_text("scratch\n")
    assert not lifecycle.source_is_dirty(repo), "an untracked non-code file is not source"
    lifecycle.tree_commit(repo, "tcat-fit")
    (repo / "src" / "pkg" / "new.py").write_text("y = 2\n")
    assert lifecycle.source_is_dirty(repo)
    with pytest.raises(lifecycle.LifecycleError, match="uncommitted changes to its source"):
        lifecycle.tree_commit(repo, "tcat-fit")
