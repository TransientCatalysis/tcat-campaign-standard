"""Freezing a campaign and holding a notebook (schema 0.7.0), end to end on a
synthetic campaign. Neither may weaken what `check` guarantees: every exhibit ran
on exactly the code the record names."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tcat_campaign import cli, lifecycle, record as rec

from test_record_and_cli import IDENTITY, _executed_notebook, _fake_tool, _record, _store_with, campaign  # noqa: F401

NEW = "0.1.0+0badc0de"
NB = "examples/exhibit.ipynb"


def _git(root, *args):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=root,
                          check=True, capture_output=True, text=True).stdout


def _commit(root, msg="y"):
    _git(root, "add", "-A"); _git(root, "commit", "-q", "--allow-empty", "-m", msg)


def _move_tool(tmp_path, identity=NEW):
    """main moved on: the installed tcat-fit is now another identity, and the pin follows."""
    _fake_tool(tmp_path / "bin", "tcat-fit", identity)


@pytest.fixture
def no_lock(monkeypatch):
    """The lock reads the real environment and real repositories; its own tests are below."""
    monkeypatch.setattr(lifecycle, "lock_lines", lambda record, package, owners=(): ["tcat-fit @ git+https://x@abc"])


# ------------------------------------------------------------------------ hold

def test_an_expensive_notebook_can_be_held_while_the_pins_move_on(campaign, tmp_path, capsys):
    _move_tool(tmp_path)
    assert cli.main(["pin", str(campaign)]) == 0
    assert cli.main(["check", str(campaign)]) == 1, "the exhibit ran on the old code"

    assert cli.main(["hold", NB, "--root", str(campaign), "--reason", "six hours on 32 cores"]) == 0
    held = rec.load(campaign)["held"][0]
    assert held["tools"] == [{"name": "tcat-fit", "version": "0.1.0", "digest": "deadbeef"}]
    from packaging.version import Version
    assert Version(rec.load(campaign)["schema_version"]) >= Version("0.7.0"), "a 0.3.0 record cannot carry `held`"
    capsys.readouterr()
    assert cli.main(["check", str(campaign)]) == 0
    out = capsys.readouterr().out
    assert f"held: {NB} at tcat-fit {IDENTITY}" in out and "(1 held)" in out


def test_a_hold_never_hides_a_notebook_that_ran_on_something_else(campaign, tmp_path, capsys):
    _move_tool(tmp_path); cli.main(["pin", str(campaign)])
    cli.main(["hold", NB, "--root", str(campaign), "--reason", "six hours on 32 cores"])
    (campaign / NB).write_text(_executed_notebook(identity="0.1.0+e004efa9"))
    _commit(campaign)
    capsys.readouterr()
    assert cli.main(["check", str(campaign)]) == 1
    assert f"ran tcat-fit 0.1.0+e004efa9; the campaign pins {IDENTITY}" in capsys.readouterr().err


def test_releasing_a_hold_puts_the_notebook_back_under_the_pins(campaign, tmp_path, capsys):
    _move_tool(tmp_path); cli.main(["pin", str(campaign)])
    cli.main(["hold", NB, "--root", str(campaign), "--reason", "six hours on 32 cores"])
    assert cli.main(["release", NB, "--root", str(campaign)]) == 0
    assert "held" not in rec.load(campaign)
    assert cli.main(["check", str(campaign)]) == 1, "released, it must be re-executed on the pins"


def test_only_a_committed_clean_exhibit_can_be_held(campaign, capsys):
    (campaign / "examples" / "draft.ipynb").write_text(_executed_notebook())
    assert cli.main(["hold", "examples/draft.ipynb", "--root", str(campaign), "--reason", "too slow to run"]) == 1
    assert "not a committed notebook" in capsys.readouterr().err
    (campaign / NB).write_text(_executed_notebook("dirty")); _commit(campaign)
    assert cli.main(["hold", NB, "--root", str(campaign), "--reason", "too slow to run"]) == 1
    assert "cannot be recovered" in capsys.readouterr().err


def test_a_hold_naming_a_notebook_that_is_gone_is_a_problem(campaign, tmp_path, capsys):
    cli.main(["hold", NB, "--root", str(campaign), "--reason", "six hours on 32 cores"])
    _git(campaign, "rm", "-q", NB); _commit(campaign)
    assert cli.main(["check", str(campaign)]) == 1
    assert f"holds {NB}, which is not a committed notebook" in capsys.readouterr().err


def test_an_artifact_at_a_held_identity_is_accepted_and_no_other(tmp_path):
    store, aid = _store_with(tmp_path, "deadbeef" + "0" * 56)
    record = _record([{"name": "tcat-fit", "kind": "tool", "version": "0.1.0", "digest": "0badc0de"}])
    record["artifacts"] = [{"ref": aid, "kind": "artifact", "role": "the fit"}]
    assert rec.store_problems(record, store), "not held: the stale artifact is named"
    assert rec.store_problems(record, store, held={("tcat-fit", IDENTITY)}) == []
    assert rec.store_problems(record, store, held={("tcat-fit", "0.1.0+11111111")})


# ---------------------------------------------------------------------- freeze

def test_a_frozen_campaign_is_checked_against_its_own_pins_and_never_repinned(campaign, no_lock, capsys):
    _commit(campaign)
    assert cli.main(["freeze", str(campaign), "--reason", "published with the paper"]) == 0
    record = rec.load(campaign)
    assert record["status"] == "complete" and record["freeze"]["environment"] == lifecycle.LOCK_NAME
    assert (campaign / lifecycle.LOCK_NAME).read_text().splitlines()[-1] == "tcat-fit @ git+https://x@abc"
    capsys.readouterr()
    assert cli.main(["check", str(campaign)]) == 0
    assert "frozen" in capsys.readouterr().out
    assert cli.main(["pin", str(campaign)]) == 1
    assert "frozen" in capsys.readouterr().err


def test_a_frozen_campaign_on_the_wrong_toolchain_says_how_to_install_the_right_one(campaign, tmp_path, no_lock, capsys):
    cli.main(["freeze", str(campaign), "--reason", "published with the paper"])
    _move_tool(tmp_path)
    capsys.readouterr()
    assert cli.main(["check", str(campaign)]) == 1
    assert f"pip install -r {lifecycle.LOCK_NAME}" in capsys.readouterr().err


def test_a_frozen_campaign_without_its_lock_cannot_be_reinstalled(campaign, no_lock, capsys):
    cli.main(["freeze", str(campaign), "--reason", "published with the paper"])
    (campaign / lifecycle.LOCK_NAME).unlink()
    assert cli.main(["check", str(campaign)]) == 1
    assert "nobody can reinstall" in capsys.readouterr().err


def test_only_a_consistent_campaign_without_holds_can_be_frozen(campaign, tmp_path, no_lock, capsys):
    _move_tool(tmp_path); cli.main(["pin", str(campaign)])
    assert cli.main(["freeze", str(campaign), "--reason", "published with the paper"]) == 1
    assert "passes `tcat-campaign check`" in capsys.readouterr().err
    cli.main(["hold", NB, "--root", str(campaign), "--reason", "six hours on 32 cores"])
    assert cli.main(["freeze", str(campaign), "--reason", "published with the paper"]) == 1
    assert "release every held notebook" in capsys.readouterr().err


def test_unfreezing_is_recorded_and_returns_the_campaign_to_main(campaign, no_lock, capsys):
    cli.main(["freeze", str(campaign), "--reason", "dormant until spring"])
    assert cli.main(["unfreeze", str(campaign), "--reason", "Gabriel is extending the axial fits"]) == 0
    record = rec.load(campaign)
    assert "freeze" not in record and record["status"] == "active"
    assert "Unfrozen" in record["notes"] and "dormant until spring" in record["notes"]
    assert not (campaign / lifecycle.LOCK_NAME).exists()


def test_a_published_campaign_is_not_unfrozen_in_place_by_default(campaign, no_lock, capsys):
    cli.main(["freeze", str(campaign), "--reason", "published with the paper"])
    r = rec.load(campaign); r["maturity"] = {"rung": "published"}; rec.save(campaign, r)
    assert cli.main(["unfreeze", str(campaign), "--reason", "extend it"]) == 1
    assert "start a new campaign" in capsys.readouterr().err
    assert cli.main(["unfreeze", str(campaign), "--reason", "erratum to figure 3", "--in-place"]) == 0


# ----------------------------------------------------------------- frozen PRs

@pytest.fixture
def frozen(campaign, no_lock):
    cli.main(["freeze", str(campaign), "--reason", "published with the paper"])
    _commit(campaign, "freeze")
    return campaign


def test_freezing_and_unfreezing_are_themselves_allowed_changes(campaign, no_lock):
    _commit(campaign)
    cli.main(["freeze", str(campaign), "--reason", "published with the paper"]); _commit(campaign, "freeze")
    assert lifecycle.frozen_diff_problems(campaign) == []
    cli.main(["unfreeze", str(campaign), "--reason", "new axial work"])
    (campaign / NB).write_text(_executed_notebook(sha="fff0000")); _commit(campaign, "unfreeze and redo")
    assert lifecycle.frozen_diff_problems(campaign) == []


@pytest.mark.parametrize("path", ["README.md", "docs/figure-notes.md", ".github/workflows/x.yml", "LICENSE"])
def test_prose_and_ci_may_change_in_a_frozen_campaign(frozen, path):
    (frozen / path).parent.mkdir(parents=True, exist_ok=True); (frozen / path).write_text("x\n"); _commit(frozen)
    assert lifecycle.frozen_diff_problems(frozen) == []


def test_the_record_may_change_how_it_is_described_but_not_what_it_pins(frozen):
    r = rec.load(frozen); r["notes"] = "Cited in the 2026 paper."; r["maturity"] = {"rung": "superseded"}
    rec.save(frozen, r); _commit(frozen)
    assert lifecycle.frozen_diff_problems(frozen) == []
    r["spokes"][1]["digest"] = "0badc0de"; rec.save(frozen, r); _commit(frozen)
    assert any("changes what a frozen campaign computed" in p for p in lifecycle.frozen_diff_problems(frozen))


def test_a_frozen_campaigns_science_is_refused_with_the_way_out(frozen, capsys):
    (frozen / NB).write_text(_executed_notebook(sha="fff0000")); _commit(frozen)
    assert cli.main(["frozen-diff", str(frozen)]) == 1
    err = capsys.readouterr().err
    assert f"{NB}: part of the study's science" in err and "tcat-campaign unfreeze" in err


# ----------------------------------------------------------------------- drift

def test_drift_names_the_pinned_code_that_moved_on_main(frozen, tmp_path, capsys):
    assert cli.main(["drift", str(frozen)]) == 0
    assert "no pinned code has moved" in capsys.readouterr().out
    _move_tool(tmp_path)
    assert cli.main(["drift", str(frozen)]) == 0, "informational, never a failure"
    assert f"`tcat-fit`: pinned {IDENTITY}; main is now {NEW}" in capsys.readouterr().out


# ------------------------------------------------------------------ the lock

def test_the_lock_records_a_clean_pushed_commit_and_refuses_anything_else(tmp_path):
    repo = tmp_path / "tcat-fit"; (repo / "src").mkdir(parents=True)
    _git(repo, "init", "-q")
    (repo / "src" / "m.py").write_text("x = 1\n"); _commit(repo, "code")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    head = _git(repo, "rev-parse", "HEAD").strip()
    assert lifecycle.tree_commit(repo, "tcat-fit") == head

    (repo / "notes.txt").write_text("scratch\n")          # untracked, not source: allowed
    (repo / "README.md").write_text("prose\n"); _git(repo, "add", "README.md")
    assert lifecycle.tree_commit(repo, "tcat-fit") == head

    (repo / "src" / "m.py").write_text("x = 2\n")         # uncommitted CODE: refused
    with pytest.raises(lifecycle.LifecycleError, match="uncommitted changes to its source"):
        lifecycle.tree_commit(repo, "tcat-fit")
    _git(repo, "checkout", "--", "src")

    _git(repo, "commit", "-qm", "unpushed")                # not on origin/main: refused
    with pytest.raises(lifecycle.LifecycleError, match="not on origin/main"):
        lifecycle.tree_commit(repo, "tcat-fit")


# ------------------------------------------------------- the lock, outside the org

def test_a_github_url_is_read_in_every_form_pip_and_git_record():
    g = lifecycle.github_slug
    assert g("https://github.com/TransientCatalysis/tcat-fit.git") == ("TransientCatalysis", "tcat-fit")
    assert g("git+https://x-access-token:t0k@github.com/jdoe/tcat-echem.git@deadbeef") == ("jdoe", "tcat-echem")
    assert g("git@github.com:jdoe/pbe.models.git") == ("jdoe", "pbe.models")
    assert g("file:///tmp/tcat-fit") is None


class _Dist:
    def __init__(self, name):
        self.metadata = {"Name": name}; self.version = "1.0"


def test_the_lock_installs_each_first_party_package_from_where_it_lives(monkeypatch):
    """A `tcat-` package in a student's own account is first-party to THEIR campaign
    and is locked at their url, never rewritten to an org repository that does not
    exist; one in somebody else's account is third-party, installed without the token."""
    dists = {n: (_Dist(n), None) for n in ("tcat-fit", "tcat-echem", "tcat-borrowed", "numpy")}
    homes = {"tcat-fit": ("TransientCatalysis", "tcat-fit"), "tcat-echem": ("JDoe", "tcat-echem"),
             "tcat-borrowed": ("someone-else", "tcat-borrowed"), "numpy": None}
    monkeypatch.setattr(lifecycle, "_closure", lambda start: dists)
    monkeypatch.setattr(lifecycle, "_source_slug", lambda d: homes[d.metadata["Name"]])
    monkeypatch.setattr(lifecycle, "_org_commit", lambda d: "c0ffee")
    monkeypatch.setattr(lifecycle, "_direct_url", lambda d: (
        {"url": "https://github.com/someone-else/tcat-borrowed.git", "vcs_info": {"commit_id": "beef"}}
        if d.metadata["Name"] == "tcat-borrowed" else {}))
    lines = lifecycle.lock_lines({"spokes": []}, None, owners=("TransientCatalysis", "jdoe"))
    assert "tcat-fit @ git+https://github.com/TransientCatalysis/tcat-fit.git@c0ffee" in lines
    assert "tcat-echem @ git+https://github.com/JDoe/tcat-echem.git@c0ffee" in lines, "owner names ignore case"
    assert "tcat-borrowed @ git+https://github.com/someone-else/tcat-borrowed.git@beef" in lines
    assert "numpy==1.0" in lines
    assert lines.index("numpy==1.0") > lines.index("tcat-echem @ git+https://github.com/JDoe/tcat-echem.git@c0ffee")


def test_a_campaigns_owner_is_read_from_its_origin(tmp_path):
    _git(tmp_path, "init", "-q")
    assert lifecycle.campaign_owner(tmp_path) is None
    _git(tmp_path, "remote", "add", "origin", "git@github.com:jdoe/crystal-study.git")
    assert lifecycle.campaign_owner(tmp_path) == "jdoe"
