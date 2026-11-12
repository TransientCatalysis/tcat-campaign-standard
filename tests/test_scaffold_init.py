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


def _git_init(root: Path) -> None:
    """A campaign is a repository: `check` lists the COMMITTED notebooks through git
    and fails when git cannot answer, so the skeleton is checked as a repository."""
    import subprocess

    subprocess.run(["git", "init", "-q"], cwd=root, check=True)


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
    _git_init(root)
    problems = cli.check(root)
    # Every finding is about the pins -- none listed yet (the skeleton names no
    # tools; each study lists its own), unwritten, or naming a tool this
    # environment does not have -- and nothing structural. Which of the two a
    # given tool reports depends on what is installed where the test runs.
    assert problems and all(p.startswith("pin:") or "pins nothing" in p for p in problems), problems
    assert not list(root.rglob("*.tmpl")) and not list(root.rglob("dot-*"))


def test_a_campaign_in_a_personal_account_is_its_owners_and_still_installs_the_toolchain(tmp_path):
    """A student's campaign in their own account: its url, copyright and citation
    are theirs -- not the collaboration's, which they are not part of -- while the
    toolchain links and CI still point at the org, where the code actually is."""
    root = tmp_path / "crystal-study"
    rc = cli.main(["init", str(root), "--owner", "jdoe", "--answers",
                   _answers(tmp_path, spoke_id="crystal-study", kind="campaign", name="Does seeding shift nucleation?")])
    assert rc == 0
    licence = (root / "LICENSE").read_text()
    assert "TransientCatalysis collaboration" not in licence
    assert "A Maintainer, An Instrument Owner" in licence
    assert "PSU" not in licence and "tcat-data-psu" not in licence, "the CO-ox note belongs to tcat-campaign-coox, not the skeleton"
    assert "TransientCatalysis collaboration" not in (root / "README.md").read_text()
    cff = (root / "CITATION.cff").read_text()
    assert 'repository-code: "https://github.com/jdoe/crystal-study"' in cff
    assert "TransientCatalysis collaboration" not in cff
    assert "github.com/TransientCatalysis/tcat-campaign-standard" in cff
    pyproject = (root / "pyproject.toml").read_text()
    assert "https://github.com/jdoe/crystal-study" in pyproject
    assert "github.com/TransientCatalysis/tcat-campaign-standard" in pyproject
    ci = (root / ".github" / "workflows" / "campaign.yml").read_text()
    assert "github.com/TransientCatalysis/tcat-data-standard" in ci and "REPOSITORY" in ci
    _git_init(root)
    problems = cli.check(root)
    assert problems and all(p.startswith("pin:") or "pins nothing" in p for p in problems), problems


def test_a_campaign_in_the_org_keeps_the_collaboration_line(tmp_path):
    root = tmp_path / "org-study"
    assert cli.main(["init", str(root), "--answers", _answers(tmp_path, spoke_id="org-study", kind="campaign")]) == 0
    assert "TransientCatalysis collaboration" in (root / "LICENSE").read_text()
    assert 'repository-code: "https://github.com/TransientCatalysis/org-study"' in (root / "CITATION.cff").read_text()


def _gate_problems(workflow_text: str) -> list[str]:
    """The org security gate's credential rule (TransientCatalysis/.github,
    security.yml), replayed on one workflow: no step may name a github.com account
    other than the org in a URL while a token is in scope."""
    import re

    import yaml

    doc = yaml.safe_load(workflow_text) or {}
    out = []
    for job in (doc.get("jobs") or {}).values():
        for step in job.get("steps") or []:
            run = step.get("run") or ""
            env = {**(doc.get("env") or {}), **(job.get("env") or {}), **(step.get("env") or {})}
            secret = [k for k, v in env.items() if "secret" in str(v).lower() or "TOKEN" in k.upper()]
            third = [u for u in re.findall(r'(?:git\+)?https://[^\s"\']+', run)
                     if "github.com/" in u and "github.com/TransientCatalysis/" not in u and "pip install" in run]
            if third and secret:
                out.append(f"{step.get('name')}: {third[0]}")
    return out


def test_an_org_campaigns_workflow_passes_the_org_security_gate(tmp_path):
    """tcat-campaign-standard#12: the first org campaign from this skeleton failed the
    gate, because its workflow attached the token to `github.com/${OWNER}/` and to all
    of github.com. In the org the token reaches the org alone, and third-party
    toolchain lines install in a step with no token."""
    root = tmp_path / "org-study"
    assert cli.main(["init", str(root), "--answers", _answers(tmp_path, spoke_id="org-study", kind="campaign")]) == 0
    ci = (root / ".github" / "workflows" / "campaign.yml").read_text()
    assert _gate_problems(ci) == []
    assert "x-access-token:${HUB_TOKEN}@github.com/${OWNER}" not in ci
    assert "x-access-token:${HUB_TOKEN}@github.com/.insteadOf" not in ci
    assert "third-party lines -- no credential" in ci


def test_a_personal_campaign_attaches_the_token_to_its_owner_too(tmp_path):
    """Option 1 of #12 (PI, 2026-10-12): students drive their own campaigns, whose
    tools may live in their own accounts. `init --owner` writes the owner's line
    into every credential block, by name; the org's line stays."""
    root = tmp_path / "crystal-study"
    assert cli.main(["init", str(root), "--owner", "jdoe", "--answers",
                     _answers(tmp_path, spoke_id="crystal-study", kind="campaign")]) == 0
    ci = (root / ".github" / "workflows" / "campaign.yml").read_text()
    n_blocks = ci.count("GIT_CONFIG_KEY_0=")
    assert n_blocks >= 2
    assert ci.count('@github.com/jdoe/.insteadOf"') == n_blocks
    assert ci.count("@github.com/TransientCatalysis/.insteadOf") == n_blocks
    assert "GIT_CONFIG_COUNT=1" not in ci
