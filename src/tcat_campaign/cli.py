"""`tcat-campaign`: check, pin, init, and the lifecycle of a campaign.

check        the record exists and validates; every pin is the installed identity; the
             repository implements no tool; every committed notebook ran to completion,
             records a recoverable git_sha, and ran on the pins (or, if HELD, on exactly
             its held identities); the fingerprint index (if any) is current.
pin          rewrite the record's tool and library pins from the installed toolchain.
init         start a campaign repository from the skeleton this standard ships.
freeze       check it against its own pins from now on, never main (see lifecycle.py).
unfreeze     go back to tracking main; recorded, and refused in place when published.
hold         keep one expensive notebook at the identities it last ran on.
release      put a held notebook back under the pins.
drift        for a frozen campaign: which pinned code has since moved on main.
frozen-diff  for a pull request: refuse changes to a frozen campaign's science.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from . import record as rec

UNRECOVERABLE = ("dirty", "unknown")


class NotebookListingError(RuntimeError):
    """`git ls-files` could not list the committed notebooks, so none were checked."""


def committed_notebooks(root: Path) -> list[Path]:
    """Every notebook git tracks under `root`.

    Raises when git cannot answer (not a repository, git missing): an empty answer
    there used to read as "0 committed notebook(s) clean", a check that passed
    without looking at anything.
    """
    try:
        out = subprocess.run(["git", "ls-files", "-z", "*.ipynb", "**/*.ipynb"], cwd=root,
                             capture_output=True, text=True)
    except OSError as exc:
        raise NotebookListingError(f"git could not be run in {root}: {exc}") from None
    if out.returncode != 0:
        raise NotebookListingError(f"`git ls-files` failed in {root}: {out.stderr.strip() or out.returncode}")
    return sorted({root / line for line in out.stdout.split("\0") if line.strip()})


def notebook_shas(path: Path) -> list[str]:
    """Every git sha a notebook's OUTPUTS record, in either rendering: dumped JSON
    (`"git_sha": "..."`) or printed text (`git_sha     52cee1b`). A check that read
    only one rendering passed a dirty run rendered the other way."""
    nb = json.loads(path.read_text(encoding="utf-8"))
    found: list[str] = []
    for cell in nb["cells"]:
        for output in cell.get("outputs", []):
            blob = "".join(output.get("text", []) or [])
            blob += "".join((output.get("data", {}) or {}).get("text/plain", []) or [])
            found += re.findall(r'"git_sha"\s*:\s*"([^"]+)"', blob)
            found += re.findall(r"^git_sha\s+(\S+)", blob, re.M)
            found += re.findall(r"git_sha[:=]\s*(\S+)", blob)
    return found


# `tool        tcat-calibrate   0.1.0+93d6d8b2   (tcat-calibrate-ms)`: the declared
# name, the identity, and -- in parentheses -- the repository that implements it,
# which is what a pin names. Either name matches a pin.
IDENTITY_LINE = re.compile(r"\b(tcat-[a-z][a-z-]*)\s+(\d+\.\d+\.\d+\+[0-9a-f]{8})\b(?:\s+\((tcat-[a-z][a-z-]*)\))?")


def notebook_identities(path: Path) -> dict[str, set[str]]:
    """Tool identities a notebook's OUTPUTS record, by tool name -- what the exhibit
    actually ran, as printed from the artifacts' provenance."""
    nb = json.loads(path.read_text(encoding="utf-8"))
    found: dict[str, set[str]] = {}
    for cell in nb["cells"]:
        for output in cell.get("outputs", []):
            blob = "".join(output.get("text", []) or [])
            blob += "".join((output.get("data", {}) or {}).get("text/plain", []) or [])
            for name, identity, repo in IDENTITY_LINE.findall(blob):
                found.setdefault(name, set()).add(identity)
                if repo:
                    found.setdefault(repo, set()).add(identity)
    return found


def effective_pins(pins: list[dict], hold: dict | None) -> list[dict]:
    """The pins a notebook is held to: the campaign's, with a hold's identities
    replacing them name by name."""
    if not hold:
        return pins
    held = {t["name"]: t for t in hold["tools"]}
    return [{**p, **held[p["name"]]} if p["name"] in held else p for p in pins]


def notebook_problems(path: Path, pins: list[dict] | None = None) -> list[str]:
    nb = json.loads(path.read_text(encoding="utf-8"))
    code = [c for c in nb["cells"] if c["cell_type"] == "code"]
    problems = []
    unrun = [i for i, c in enumerate(code) if not c.get("execution_count")]
    if code and unrun:
        problems.append(f"{path.name}: {len(unrun)} of {len(code)} code cells never ran (an un-executed "
                        "document was written over the exhibit)")
    errors = sum(1 for c in code for o in c.get("outputs", []) if o.get("output_type") == "error")
    if errors:
        problems.append(f"{path.name}: {errors} cell(s) with error output")
    text = path.read_text(encoding="utf-8")
    if "@dirty" in text:
        problems.append(f"{path.name}: records a tool identity at @dirty")
    shas = notebook_shas(path)
    if not shas:
        problems.append(f"{path.name}: records no git_sha in its outputs -- print at least one "
                        "artifact's provenance so the code behind its numbers is recoverable")
    bad = sorted({s for s in shas if s in UNRECOVERABLE})
    if bad:
        problems.append(f"{path.name}: records git_sha {bad}; the code that produced it cannot be recovered")
    # The exhibit must have been produced by the PINNED toolchain: a notebook that
    # prints `tcat-fit 0.1.0+e004efa9` while the record pins 0.1.0+2d98973e was
    # executed against other code than the lockfile names. Re-execute, or re-pin.
    for pin in pins or []:
        if pin.get("kind", "tool") != "tool" or not pin.get("digest"):
            continue
        want = f"{pin.get('version')}+{pin['digest'][:8]}"
        for have in sorted(notebook_identities(path).get(pin["name"], ())):
            if have != want:
                problems.append(f"{path.name}: ran {pin['name']} {have}; the campaign pins {want} -- "
                                "re-execute the notebook on the pinned toolchain, or re-pin")
    return problems


def tool_definitions(root: Path) -> list[str]:
    """Files under src/ that define a Tool -- a campaign implements none."""
    src = Path(root) / "src"
    return sorted(str(p.relative_to(root)) for p in src.rglob("*.py") if "Tool(" in p.read_text(encoding="utf-8")) if src.is_dir() else []


def check(root: Path, store: str | None = None, seeds: list | None = None,
          notes: list | None = None) -> list[str]:
    """Every problem, by name. `notes` collects what is reported but is not a
    problem -- a held notebook, a frozen campaign -- so the caller can say so."""
    from . import lifecycle

    problems: list[str] = []
    notes = notes if notes is not None else []
    try:
        record = rec.load(root)
    except FileNotFoundError as exc:
        return [str(exc)]
    problems += [f"campaign.json: {p}" for p in rec.validation_problems(record)]
    problems += [f"campaign.json: {p}" for p in rec.name_problems(record)]
    if not rec.pins(record):
        problems.append("campaign.json: pins nothing -- `spokes` has no {name, version, digest} entry, so the "
                        "record cannot say which code produced this study")
    frozen = lifecycle.is_frozen(record)
    if frozen:
        f = record["freeze"]
        notes.append(f"frozen {f['date']} ({f['reason']}): checked against its own pins, never main")
        if not (Path(root) / f["environment"]).exists():
            problems.append(f"campaign.json: freeze.environment names {f['environment']}, which is not in the "
                            "repository -- nobody can reinstall the code this campaign is frozen at")
    pin_issues = rec.pin_problems(record)
    if frozen and pin_issues:
        pin_issues.append(f"this campaign is FROZEN at these pins: install them with "
                          f"`pip install -r {record['freeze']['environment']}`, not from main")
    problems += [f"pin: {p}" for p in pin_issues]
    held = {h["notebook"]: h for h in lifecycle.holds(record)}
    if store:
        held_ids = {(t["name"], f"{t['version']}+{t['digest'][:8]}") for h in held.values() for t in h["tools"]}
        problems += [f"artifact: {p}" for p in rec.store_problems_at(record, store, seeds=seeds, held=held_ids)]
    problems += [f"{f}: defines a Tool; a campaign implements no tool (that is a tool spoke)" for f in tool_definitions(root)]
    top = Path(root).resolve()
    try:
        listed = committed_notebooks(root)
    except NotebookListingError as exc:
        problems.append(f"notebook: {exc} -- no committed notebook was checked")
        listed = []
    committed = {p.resolve().relative_to(top).as_posix(): p.resolve() for p in listed}
    for rel in sorted(set(held) - set(committed)):
        problems.append(f"campaign.json: holds {rel}, which is not a committed notebook")
    for rel, nb in committed.items():
        hold = held.get(rel)
        problems += [f"notebook: {p}" for p in notebook_problems(nb, effective_pins(rec.pins(record), hold))]
        if hold:
            moved = [f"{t['name']} {t['version']}+{t['digest'][:8]}" for t in hold["tools"]
                     if any(p["name"] == t["name"] and p.get("digest", "")[:8] != t["digest"][:8]
                            for p in rec.pins(record))]
            notes.append(f"held: {rel} at {', '.join(moved) if moved else 'the current pins'} "
                         f"(since {hold['date']}: {hold['reason']})")
    if (Path(root) / ".tcat-fingerprint.json").exists():
        from tcat_data.spoke import check_fingerprint
        problems += [f"fingerprint: {f}" for f in check_fingerprint(Path(root))]
    return problems


def main(argv=None) -> int:
    from . import lifecycle

    p = argparse.ArgumentParser(prog="tcat-campaign", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    from . import __version__
    p.add_argument("--version", action="version", version=f"tcat-campaign {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="record, pins, no tools, notebooks, fingerprint")
    c.add_argument("root", nargs="?", default=".")
    c.add_argument("--store", default=os.environ.get("TCAT_STORE"),
                   help="resolve the artifacts the record names and check they were produced by "
                        "the pinned toolchain. Without it that half is SKIPPED, and the summary "
                        "says so rather than implying it passed.")
    q = sub.add_parser("pin", help="rewrite the record's pins from the installed toolchain")
    q.add_argument("root", nargs="?", default=".")
    i = sub.add_parser("init", help="start a campaign repository from the skeleton this standard ships (= tcat-spoke init --kind campaign)")
    i.add_argument("root")
    i.add_argument("--answers", help="a JSON file of answers, so an agent can drive this")
    i.add_argument("--owner", help="the GitHub account that will hold the campaign, when it is not the "
                   "TransientCatalysis org (a student's own account, say)")
    f = sub.add_parser("freeze", help="check this campaign against its own pins from now on, never main")
    f.add_argument("root", nargs="?", default=".")
    f.add_argument("--reason", required=True, help="why: published, dormant, too expensive to keep re-running")
    f.add_argument("--status", default="complete", choices=["complete", "abandoned"])
    f.add_argument("--by", help="who decided")
    f.add_argument("--store", default=os.environ.get("TCAT_STORE"),
                   help="resolve the artifacts the record names and check they were produced by the "
                        "pinned toolchain before freezing (default: $TCAT_STORE). Without it that half "
                        "of the check is SKIPPED, and freeze says so.")
    u = sub.add_parser("unfreeze", help="track main again (recorded; refused in place when published)")
    u.add_argument("root", nargs="?", default=".")
    u.add_argument("--reason", required=True)
    u.add_argument("--in-place", action="store_true",
                   help="unfreeze a PUBLISHED campaign in place rather than starting a new one")
    h = sub.add_parser("hold", help="keep one notebook at the identities it last ran on")
    h.add_argument("notebook", help="repository-relative path of a committed notebook")
    h.add_argument("--root", default=".")
    h.add_argument("--reason", required=True, help="why it is too expensive to re-run on every tool change")
    r = sub.add_parser("release", help="put a held notebook back under the pins")
    r.add_argument("notebook")
    r.add_argument("--root", default=".")
    d = sub.add_parser("drift", help="for a frozen campaign: which pinned code has moved on main (informational)")
    d.add_argument("root", nargs="?", default=".")
    g = sub.add_parser("frozen-diff", help="for a pull request: refuse changes to a frozen campaign's science")
    g.add_argument("root", nargs="?", default=".")
    g.add_argument("--base", default="HEAD^1",
                   help="what the change is measured against; HEAD^1 is the base of a pull request's merge commit")
    args = p.parse_args(argv)
    if args.command == "init":
        from tcat_data.spoke_cli import main as spoke_main
        return spoke_main(["init", args.root, "--kind", "campaign"]
                          + (["--answers", args.answers] if args.answers else [])
                          + (["--owner", args.owner] if args.owner else []))
    root = Path(args.root).resolve()
    try:
        if args.command == "freeze":
            if not args.store:
                print("tcat-campaign freeze: ARTIFACT REFS NOT RESOLVED (no --store and no TCAT_STORE): "
                      "the record's artifacts were NOT audited against the pins before freezing. Pass "
                      "--store to audit them.", file=sys.stderr)
            block = lifecycle.freeze(root, args.reason, status=args.status, by=args.by, store=args.store)
            audited = (f"artifacts audited against {args.store}" if args.store
                       else "artifacts NOT audited (no store)")
            print(f"frozen {block['date']}; {audited}; environment lock written to {block['environment']}. "
                  f"Commit {rec.RECORD} and {block['environment']} together.")
            return 0
        if args.command == "unfreeze":
            was = lifecycle.unfreeze(root, args.reason, in_place=args.in_place)
            print(f"unfrozen (was frozen {was['date']}: {was['reason']}); status is active. "
                  "Run `tcat-campaign pin` against main and re-execute what `check` lists.")
            return 0
        if args.command == "hold":
            entry = lifecycle.hold(root, args.notebook, args.reason)
            ids = ", ".join(f"{t['name']} {t['version']}+{t['digest'][:8]}" for t in entry["tools"])
            print(f"held {entry['notebook']} at {ids}")
            return 0
        if args.command == "release":
            entry = lifecycle.release(root, args.notebook)
            print(f"released {entry['notebook']}; it is held to the campaign pins again -- re-execute it "
                  "if `tcat-campaign check` says it ran on other code")
            return 0
    except lifecycle.LifecycleError as exc:
        print(f"tcat-campaign {args.command}: {exc}", file=sys.stderr)
        return 1
    if args.command == "drift":
        record = rec.load(root)
        if not lifecycle.is_frozen(record):
            print(f"{root.name} is not frozen; drift is reported for frozen campaigns only", file=sys.stderr)
            return 1
        lines = lifecycle.drift_lines(record)
        print("\n".join(lines) if lines else "no pinned code has moved on main since the freeze")
        return 0
    if args.command == "frozen-diff":
        problems = lifecycle.frozen_diff_problems(root, args.base)
        for line in problems:
            print(line, file=sys.stderr)
        return 1 if problems else 0
    if args.command == "pin":
        if lifecycle.is_frozen(rec.load(root)):
            print("tcat-campaign pin: the campaign is frozen at its pins; `tcat-campaign unfreeze` first",
                  file=sys.stderr)
            return 1
        record = rec.repin(rec.load(root))
        rec.save(root, record)
        for pin in rec.pins(record):
            if pin.get("kind") != "data":
                print(f"  {pin['name']:20s} {pin.get('kind', 'tool'):8s} {pin['version']}+{pin['digest'][:8]}")
        print(f"pinned {sum(1 for x in rec.pins(record) if x.get('kind') != 'data')} identities into {rec.RECORD}")
        return 0
    seeds: list = []
    notes: list = []
    problems = check(root, store=getattr(args, "store", None), seeds=seeds, notes=notes)
    for seed in (s for s in seeds if not s.get("audited")):
        print(f"seed: {seed['seed']} (initial guess for {seed['seeds']}; {seed['tool_name']} "
              f"{seed['tool']}, minted {seed['created_at']}) -- recorded, not held to the pins")
    if any(s.get("audited") for s in seeds):
        print(f"seed: {sum(1 for s in seeds if s.get('audited'))} further seed(s) are also evidence "
              "elsewhere in the study and were audited there")
    for line in notes:
        print(line)
    for line in problems:
        print(line, file=sys.stderr)
    if problems:
        print(f"tcat-campaign check: {len(problems)} problem(s)", file=sys.stderr)
        return 1
    n_nb = len(committed_notebooks(root))
    n_held = len(lifecycle.holds(rec.load(root)))
    resolved = (f"artifacts resolved against {args.store}" if getattr(args, "store", None)
                else "ARTIFACT REFS NOT RESOLVED (no --store and no TCAT_STORE): whether this "
                     "study's own refs were produced by the pinned toolchain is unchecked")
    print(f"{root.name}: record valid, {len(rec.pins(rec.load(root)))} pin(s) satisfied, "
          f"{n_nb} committed notebook(s) clean{f' ({n_held} held)' if n_held else ''}, {resolved}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
