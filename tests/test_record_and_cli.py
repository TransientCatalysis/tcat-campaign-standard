"""The record as lockfile, and `tcat-campaign check` end to end on a synthetic campaign."""
from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

import pytest

from tcat_campaign import cli, record as rec

IDENTITY = "0.1.0+deadbeef"


def _fake_tool(bin_dir: Path, name: str, identity: str) -> None:
    bin_dir.mkdir(exist_ok=True)
    p = bin_dir / name
    p.write_text(f"#!/bin/sh\ncase \"$*\" in *--version*) echo '{name} {identity} (test)';; *) echo fit-x-2026-09-09-000000;; esac\n")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)


def _record(pins):
    return {"schema_version": "0.3.0", "campaign_id": "test-campaign", "title": "A test campaign",
            "description": "Does the lockfile hold?", "status": "active",
            "artifacts": [{"ref": "fit-x-2026-09-09-000000", "kind": "artifact", "role": "the fit"}],
            "spokes": ["tcat-data-test", *pins]}


def _executed_notebook(sha="abc1234", identity=IDENTITY):
    return json.dumps({"cells": [
        {"cell_type": "markdown", "id": "c0", "metadata": {}, "source": ["# Exhibit\n"]},
        {"cell_type": "code", "id": "c1", "metadata": {}, "execution_count": 1, "source": ["print(1)\n"],
         "outputs": [{"output_type": "stream", "name": "stdout", "text": [f'tool        tcat-fit   {identity}   (tcat-fit)\ngit_sha     {sha}\n']}]}],
        "metadata": {}, "nbformat": 4, "nbformat_minor": 5})


@pytest.fixture
def campaign(tmp_path, monkeypatch):
    _fake_tool(tmp_path / "bin", "tcat-fit", IDENTITY)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    root = tmp_path / "campaign"; root.mkdir()
    rec.save(root, _record([{"name": "tcat-fit", "kind": "tool", "version": "0.1.0", "digest": "deadbeef"}]))
    (root / "examples").mkdir(); (root / "examples" / "exhibit.ipynb").write_text(_executed_notebook())
    git = lambda *a: subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=root, check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "x")
    return root


def test_a_campaign_whose_toolchain_is_the_pinned_one_passes(campaign, capsys):
    assert cli.main(["check", str(campaign)]) == 0
    assert "1 pin(s) satisfied, 1 committed notebook(s) clean" in capsys.readouterr().out


def test_a_pin_the_installed_tool_does_not_satisfy_is_named(campaign, capsys):
    r = rec.load(campaign); r["spokes"][1]["digest"] = "9d8274df"; rec.save(campaign, r)
    assert cli.main(["check", str(campaign)]) == 1
    err = capsys.readouterr().err
    assert "tcat-fit: pinned 0.1.0+9d8274df, installed 0.1.0+deadbeef" in err


def test_pin_rewrites_the_record_from_the_installed_toolchain(campaign, capsys):
    r = rec.load(campaign); r["spokes"][1].pop("digest"); rec.save(campaign, r)
    assert cli.main(["check", str(campaign)]) == 1, "a pin without a digest is incomplete"
    assert cli.main(["pin", str(campaign)]) == 0
    assert rec.load(campaign)["spokes"][1]["digest"] == "deadbeef"
    assert rec.load(campaign)["spokes"][0] == "tcat-data-test", "data spokes stay as named"
    assert cli.main(["check", str(campaign)]) == 0


def test_a_record_that_pins_nothing_is_refused(campaign, capsys):
    rec.save(campaign, _record([]))
    assert cli.main(["check", str(campaign)]) == 1
    assert "pins nothing" in capsys.readouterr().err


def test_a_tool_defined_in_the_campaign_is_refused(campaign, capsys):
    (campaign / "src" / "tcat_test").mkdir(parents=True)
    (campaign / "src" / "tcat_test" / "cli.py").write_text("from tcat_tool.sdk.contract import Tool\nT = Tool(name='x')\n")
    assert cli.main(["check", str(campaign)]) == 1
    assert "defines a Tool" in capsys.readouterr().err


@pytest.mark.parametrize("bad, message", [
    (_executed_notebook("dirty"), "cannot be recovered"),
    (json.dumps({"cells": [{"cell_type": "code", "id": "c", "metadata": {}, "execution_count": None, "source": ["x"], "outputs": []}], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}), "never ran"),
    (_executed_notebook("abc1234").replace("git_sha     abc1234", "no provenance printed"), "records no git_sha"),
])
def test_a_committed_notebook_that_is_not_an_exhibit_is_named(campaign, capsys, bad, message):
    (campaign / "examples" / "exhibit.ipynb").write_text(bad)
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "y"], cwd=campaign, check=True)
    assert cli.main(["check", str(campaign)]) == 1
    assert message in capsys.readouterr().err


def test_a_missing_record_is_the_first_thing_reported(tmp_path, capsys):
    assert cli.main(["check", str(tmp_path)]) == 1
    assert "campaign.json" in capsys.readouterr().err


def test_a_library_pin_is_checked_against_the_installed_package(tmp_path, monkeypatch):
    pkg = tmp_path / "tcat_lib"; pkg.mkdir(); (pkg / "__init__.py").write_text('__version__ = "0.3.0"\n'); (pkg / "m.py").write_text("y = 1\n")
    import tcat_tool.sdk.identity as ident
    monkeypatch.setattr(ident, "package_dir", lambda name: pkg if name == "tcat_lib" else (_ for _ in ()).throw(LookupError(name)))
    have = rec.library_identity("tcat_lib")
    assert have.startswith("0.3.0+")
    good = _record([{"name": "tcat-lib", "kind": "library", "version": "0.3.0", "digest": have.split("+")[1]}])
    assert rec.pin_problems(good) == []
    bad = _record([{"name": "tcat-lib", "kind": "library", "version": "0.3.0", "digest": "00000000"}])
    assert rec.pin_problems(bad) and "tcat-lib" in rec.pin_problems(bad)[0]


def test_a_notebook_executed_against_an_unpinned_identity_is_named(campaign, capsys):
    """The lockfile describes what PRODUCED the exhibits. A notebook printing tcat-fit
    at one digest while the record pins another was run on other code -- found
    the day the pins were introduced, when a source sweep moved six tool digests
    after the notebooks had been executed."""
    (campaign / "examples" / "exhibit.ipynb").write_text(_executed_notebook(identity="0.1.0+e004efa9"))
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "y"], cwd=campaign, check=True)
    assert cli.main(["check", str(campaign)]) == 1
    err = capsys.readouterr().err
    assert "ran tcat-fit 0.1.0+e004efa9; the campaign pins 0.1.0+deadbeef" in err


def _store_with(tmp_path, digest, aid="fit-x-2026-09-09-abc123", inputs=(), tool="tcat-fit"):
    """A real store holding one artifact whose record carries a given identity."""
    from tcat_tool.sdk import provenance as prov
    from tcat_tool.sdk.store import LocalStore

    store = LocalStore(str(tmp_path / "store"), site="test")
    with store.staging() as work:
        (work / "payload.json").write_text("{}")
        prov.write_record(prov.build_record(
            artifact_id=aid, tool_name=tool, inputs=list(inputs), parameters={},
            durability="durable", site=store.site, tool_version="0.1.0", spoke=tool,
            source_digest=digest, git_sha_value="abc1234"), work)
        store.put(work, aid, durability="durable")
    return store, aid


def test_an_artifact_the_record_names_must_have_been_produced_by_the_pinned_toolchain(tmp_path, capsys):
    """The half pin_problems cannot see, and the one that was green while the
    record pointed at superseded work (2026-09-09)."""
    store, aid = _store_with(tmp_path, "deadbeef" + "0" * 56)
    record = _record([{"name": "tcat-fit", "kind": "tool", "version": "0.1.0", "digest": "deadbeef"}])
    record["artifacts"] = [{"ref": aid, "kind": "artifact", "role": "the fit"}]
    assert rec.store_problems(record, store) == [], "the pinned identity must pass"

    stale = {**record, "spokes": [{"name": "tcat-fit", "kind": "tool", "version": "0.1.0", "digest": "9d8274df"}]}
    problems = rec.store_problems(stale, store)
    assert problems and "recorded 0.1.0+deadbeef" in problems[0] and "pins 0.1.0+9d8274df" in problems[0]


def test_a_ref_that_is_not_in_the_store_is_named(tmp_path):
    store, _ = _store_with(tmp_path, "deadbeef" + "0" * 56)
    record = _record([{"name": "tcat-fit", "kind": "tool", "version": "0.1.0", "digest": "deadbeef"}])
    record["artifacts"] = [{"ref": "fit-gone-2026-09-09-ffffff", "kind": "artifact", "role": "missing"}]
    problems = rec.store_problems(record, store)
    assert problems and "not in LocalStore(" in problems[0]


def test_the_chain_is_walked_not_just_the_named_members(tmp_path):
    """A study points at its results; the staleness showed up in what those rest on."""
    store, parent = _store_with(tmp_path, "deadbeef" + "0" * 56, aid="conc-x-2026-09-09-aaa111",
                                tool="tcat-calibrate")
    _store_with(tmp_path, "9d8274df" + "0" * 56, aid="fit-y-2026-09-09-bbb222", inputs=[parent])
    record = _record([{"name": "tcat-fit", "kind": "tool", "version": "0.1.0", "digest": "9d8274df"},
                      {"name": "tcat-calibrate", "kind": "tool", "version": "0.1.0", "digest": "9d8274df"}])
    record["artifacts"] = [{"ref": "fit-y-2026-09-09-bbb222", "kind": "artifact", "role": "the fit"}]
    problems = rec.store_problems(record, store)
    assert problems and "conc-x-2026-09-09-aaa111" in problems[0] and "via fit-y" in problems[0]


def test_a_seed_is_recorded_and_neither_it_nor_its_ancestry_is_held_to_the_pins(tmp_path):
    """An initial guess need not be reproducible, only recorded (PI, 2026-10-01).

    tcat-fit's anchor is a seed role: an older fit, on older code, resting on an
    older concentration, seeds a fit on the pinned code. Nothing upstream of the seed
    is a problem; the seed is reported, with what it seeded."""
    store, old_conc = _store_with(tmp_path, "01d01d00" + "0" * 56, aid="conc-old-2026-09-09-aaa111",
                                  tool="tcat-calibrate")
    _store_with(tmp_path, "01d01d00" + "0" * 56, aid="fit-seed-2026-09-09-bbb222", inputs=[old_conc])
    _store_with(tmp_path, "9d8274df" + "0" * 56, aid="fit-now-2026-09-09-ccc333",
                inputs=["fit-seed-2026-09-09-bbb222"])
    record = _record([{"name": "tcat-fit", "kind": "tool", "version": "0.1.0", "digest": "9d8274df"},
                      {"name": "tcat-calibrate", "kind": "tool", "version": "0.1.0", "digest": "9d8274df"}])
    record["artifacts"] = [{"ref": "fit-now-2026-09-09-ccc333", "kind": "artifact", "role": "the fit"}]
    seeds: list = []
    assert rec.store_problems(record, store, seeds=seeds) == []
    assert [(s["seed"], s["seeds"], s["audited"]) for s in seeds] == [
        ("fit-seed-2026-09-09-bbb222", "fit-now-2026-09-09-ccc333", False)]


def test_a_fit_consumed_as_EVIDENCE_is_still_audited(tmp_path):
    """Only a seed role is exempt. tcat-reduce reads a fit as evidence about the
    mechanism, so an off-pin fit under a reduction is a problem, as before."""
    store, old_fit = _store_with(tmp_path, "01d01d00" + "0" * 56, aid="fit-old-2026-09-09-aaa111")
    _store_with(tmp_path, "9d8274df" + "0" * 56, aid="red-now-2026-09-09-bbb222", inputs=[old_fit],
                tool="tcat-reduce")
    record = _record([{"name": "tcat-fit", "kind": "tool", "version": "0.1.0", "digest": "9d8274df"},
                      {"name": "tcat-reduce", "kind": "tool", "version": "0.1.0", "digest": "9d8274df"}])
    record["artifacts"] = [{"ref": "red-now-2026-09-09-bbb222", "kind": "artifact", "role": "the reduction"}]
    seeds: list = []
    problems = rec.store_problems(record, store, seeds=seeds)
    assert seeds == [] and problems and "fit-old-2026-09-09-aaa111" in problems[0]


def test_without_a_store_the_summary_says_the_refs_were_not_resolved(campaign, capsys):
    assert cli.main(["check", str(campaign)]) == 0
    assert "ARTIFACT REFS NOT RESOLVED" in capsys.readouterr().out


def test_store_problems_works_against_a_store_that_is_not_the_local_one():
    """The reason the concrete `LocalStore` import had to go.

    A campaign checked against a remote or staged tier must behave identically,
    and until 2026-09-17 this function imported `LocalStore` by name and called
    `store.provenance()` / `store.root`, neither of which is on the Protocol --
    `local.py` lists `provenance` among the methods "nothing that takes an
    ArtifactStore may call". This fake implements the four Protocol methods and
    nothing else, so it fails if that ever creeps back.
    """
    from tcat_tool.sdk.store import ArtifactMeta

    class FourMethodStore:
        def __init__(self, records):
            self._records = records

        def __repr__(self):
            return "FourMethodStore(<in-memory>)"

        def exists(self, artifact_id):
            return artifact_id in self._records

        def get(self, artifact_id):
            raise AssertionError("store_problems must not materialise bytes to check pins")

        def put(self, path, artifact_id, *, durability):
            raise AssertionError("store_problems must not write")

        def stat(self, artifact_id):
            return ArtifactMeta(artifact_id=artifact_id, size_bytes=0, n_files=0,
                                sites=["fake"], provenance=self._records[artifact_id])

    aid = "fit-y-2026-09-09-bbb222"
    store = FourMethodStore({aid: {
        "tool": {"name": "tcat-fit", "version": "0.1.0", "source_digest": "9d8274df" + "0" * 56},
        "inputs": [],
    }})
    record = _record([{"name": "tcat-fit", "kind": "tool", "version": "0.1.0", "digest": "9d8274df"}])
    record["artifacts"] = [{"ref": aid, "kind": "artifact", "role": "the fit"}]
    assert rec.store_problems(record, store) == []

    stale = {**record, "spokes": [{"name": "tcat-fit", "kind": "tool",
                                   "version": "0.1.0", "digest": "deadbeef"}]}
    problems = rec.store_problems(stale, store)
    assert problems and "recorded 0.1.0+9d8274df" in problems[0]


def test_a_missing_artifact_names_the_store_it_was_not_in():
    """`{store!r}` rather than `{store.root}`: a LocalStore prints its root, and a
    future tier prints whatever identifies it, without this function knowing."""
    from tcat_tool.sdk.store import ArtifactMeta

    class EmptyStore:
        def __repr__(self):
            return "EmptyStore(site='somewhere-else')"

        def exists(self, artifact_id):
            return False

        def get(self, artifact_id):
            raise KeyError(artifact_id)

        def put(self, path, artifact_id, *, durability):
            raise AssertionError

        def stat(self, artifact_id):
            raise KeyError(artifact_id)

    record = _record([{"name": "tcat-fit", "kind": "tool", "version": "0.1.0", "digest": "deadbeef"}])
    record["artifacts"] = [{"ref": "fit-gone-2026-09-09-ffffff", "kind": "artifact", "role": "missing"}]
    problems = rec.store_problems(record, EmptyStore())
    assert problems and "EmptyStore(site='somewhere-else')" in problems[0]
