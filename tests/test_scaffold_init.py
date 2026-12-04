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
    from tcat_data import validate_campaign
    from tcat_data.schema import CURRENT_SCHEMA_VERSION
    assert record["schema_version"] == CURRENT_SCHEMA_VERSION, "a new record is written against the installed schema"
    assert validate_campaign(record).ok
    from tcat_data import org_files
    assert org_files.drifted(root.resolve()) == [], "the five files the org security gate checks"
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
    assert "github.com/TransientCatalysis/${r}.git" in ci and "tcat-data-standard" in ci
    assert "repository secret" in ci
    _git_init(root)
    problems = cli.check(root)
    assert problems and all(p.startswith("pin:") or "pins nothing" in p for p in problems), problems


def test_a_campaign_in_the_org_keeps_the_collaboration_line(tmp_path):
    root = tmp_path / "org-study"
    assert cli.main(["init", str(root), "--answers", _answers(tmp_path, spoke_id="org-study", kind="campaign")]) == 0
    assert "TransientCatalysis collaboration" in (root / "LICENSE").read_text()
    assert 'repository-code: "https://github.com/TransientCatalysis/org-study"' in (root / "CITATION.cff").read_text()


def _gate_problems(workflow_text: str, owner: str = "TransientCatalysis") -> list[str]:
    """The org security gate's credential rule (TransientCatalysis/.github,
    security.yml), replayed on one workflow: no step may name a github.com account
    other than the org, or the calling repository's own account, in a URL while a
    token is in scope."""
    import re

    import yaml

    first_party = {"github.com/transientcatalysis/", f"github.com/{owner.lower()}/"}

    doc = yaml.safe_load(workflow_text) or {}
    out = []
    for job in (doc.get("jobs") or {}).values():
        for step in job.get("steps") or []:
            run = step.get("run") or ""
            env = {**(doc.get("env") or {}), **(job.get("env") or {}), **(step.get("env") or {})}
            secret = [k for k, v in env.items() if "secret" in str(v).lower() or "TOKEN" in k.upper()]
            third = [u for u in re.findall(r'(?:git\+)?https://[^\s"\']+', run)
                     if "github.com/" in u and not any(f in u.lower() for f in first_party)
                     and "pip install" in run]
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
    assert _gate_problems(ci, owner="jdoe") == [], "the gate runs in the owner's account too"


def test_no_credential_is_built_from_an_empty_token(tmp_path):
    """With no secret set (the public toolchain needs none), a URL carrying
    `x-access-token:` and nothing after it is a failed login on a public
    repository. Every credential use is guarded by a non-empty token."""
    import re

    root = tmp_path / "org-study"
    assert cli.main(["init", str(root), "--answers", _answers(tmp_path, spoke_id="org-study", kind="campaign")]) == 0
    ci = (root / ".github" / "workflows" / "campaign.yml").read_text()
    for step in re.split(r"\n      - ", ci):
        if "x-access-token:${HUB_TOKEN}" in step:
            assert '[ -n "${HUB_TOKEN:-}" ]' in step, step[:200]


def test_the_campaign_skeleton_pins_its_actions_and_has_no_template_mode():
    import re

    from tcat_data import scaffold

    root = scaffold.source("campaign")
    org_gate = "TransientCatalysis/.github/.github/workflows/security.yml@main"
    unpinned = [f"{wf.name}: {ref}" for wf in sorted((root / "dot-github" / "workflows").glob("*.yml"))
                for ref in re.findall(r"^\s*(?:-\s*)?uses:\s*(\S+)", wf.read_text(encoding="utf-8"), re.M)
                if ref != org_gate and not re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", ref)]
    assert unpinned == []
    banned = re.compile(r"IS_TEMPLATE|tcat-campaign-template|--private|Team plan")
    assert [p.name for p in root.rglob("*") if p.is_file() and banned.search(p.read_text(encoding="utf-8"))] == []
