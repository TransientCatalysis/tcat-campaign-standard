from __future__ import annotations

import json
from pathlib import Path

import pytest

from tcat_data.spoke_cli import main as tcat_spoke

STEWARDS = [{"name": "A Maintainer", "institution": "Example University", "role": "data_steward",
             "github": "a-maintainer", "orcid": "0000-0002-1825-0097"},
            {"name": "An Instrument Owner", "institution": "Example University", "role": "instrument_owner",
             "github": "an-instrument-owner", "orcid": "0000-0002-1825-0098"}]


def _answers(tmp_path, **fields):
    a = {"standard_version": "0.3.0", "stewards": STEWARDS, "maturity": {"rung": "sandbox"}, **fields}
    p = tmp_path / "answers.json"; p.write_text(json.dumps(a)); return str(p)

from tcat_campaign import cli


def test_init_materialises_a_campaign_whose_record_is_its_manifest(tmp_path):
    """`tcat-campaign init` (= tcat-spoke init --kind campaign): campaign.json filled,
    the example package renamed, CODEOWNERS and fingerprint written, and `check`
    left with exactly the work a newcomer must do -- pin the toolchain."""
    root = tmp_path / "demo-study"
    rc = cli.main(["init", str(root), "--answers", _answers(tmp_path, spoke_id="demo-study", kind="campaign", name="Does the demo hold?")])
    assert rc == 0
    record = json.loads((root / "campaign.json").read_text())
    assert record["campaign_id"] == "demo-study" and record["title"] == "Does the demo hold?"
    assert not (root / ".tcat-spoke.json").exists(), "a campaign's manifest is its record"
    assert (root / "src" / "tcat_demo_study" / "session.py").is_file()
    assert (root / ".github" / "CODEOWNERS").is_file() and (root / ".tcat-fingerprint.json").is_file()
    assert 'name = "demo-study"' in (root / "pyproject.toml").read_text()
    problems = cli.check(root)
    # Every finding is about the pins -- unwritten here, or naming a tool this
    # environment does not have -- and nothing structural. Which of the two a
    # given tool reports depends on what is installed where the test runs.
    assert problems and all(p.startswith("pin:") for p in problems), problems
    assert not list(root.rglob("*.tmpl")) and not list(root.rglob("dot-*"))
