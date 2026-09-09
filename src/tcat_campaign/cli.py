"""`tcat-campaign check` and `tcat-campaign pin`.

check   the record exists and validates; every pin is the installed identity; the
        repository implements no tool; every committed notebook ran to completion
        and records a recoverable git_sha; the fingerprint index (if any) is current.
pin     rewrite the record's tool and library pins from the installed toolchain.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from . import record as rec

UNRECOVERABLE = ("dirty", "unknown")


def committed_notebooks(root: Path) -> list[Path]:
    out = subprocess.run(["git", "ls-files", "*.ipynb", "**/*.ipynb"], cwd=root, capture_output=True, text=True)
    return sorted({root / line for line in out.stdout.split() if line.strip()})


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


def notebook_problems(path: Path) -> list[str]:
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
    return problems


def tool_definitions(root: Path) -> list[str]:
    """Files under src/ that define a Tool -- a campaign implements none."""
    src = Path(root) / "src"
    return sorted(str(p.relative_to(root)) for p in src.rglob("*.py") if "Tool(" in p.read_text(encoding="utf-8")) if src.is_dir() else []


def check(root: Path) -> list[str]:
    problems: list[str] = []
    try:
        record = rec.load(root)
    except FileNotFoundError as exc:
        return [str(exc)]
    problems += [f"campaign.json: {p}" for p in rec.validation_problems(record)]
    if not rec.pins(record):
        problems.append("campaign.json: pins nothing -- `spokes` has no {name, version, digest} entry, so the "
                        "record cannot say which code produced this study")
    problems += [f"pin: {p}" for p in rec.pin_problems(record)]
    problems += [f"{f}: defines a Tool; a campaign implements no tool (that is a tool spoke)" for f in tool_definitions(root)]
    for nb in committed_notebooks(root):
        problems += [f"notebook: {p}" for p in notebook_problems(nb)]
    if (Path(root) / ".tcat-fingerprint.json").exists():
        from tcat_data.spoke import check_fingerprint
        problems += [f"fingerprint: {f}" for f in check_fingerprint(Path(root))]
    return problems


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="tcat-campaign", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    from . import __version__
    p.add_argument("--version", action="version", version=f"tcat-campaign {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="record, pins, no tools, notebooks, fingerprint")
    c.add_argument("root", nargs="?", default=".")
    q = sub.add_parser("pin", help="rewrite the record's pins from the installed toolchain")
    q.add_argument("root", nargs="?", default=".")
    args = p.parse_args(argv)
    root = Path(args.root).resolve()
    if args.command == "pin":
        record = rec.repin(rec.load(root))
        rec.save(root, record)
        for pin in rec.pins(record):
            if pin.get("kind") != "data":
                print(f"  {pin['name']:20s} {pin.get('kind', 'tool'):8s} {pin['version']}+{pin['digest'][:8]}")
        print(f"pinned {sum(1 for x in rec.pins(record) if x.get('kind') != 'data')} identities into {rec.RECORD}")
        return 0
    problems = check(root)
    for line in problems:
        print(line, file=sys.stderr)
    if problems:
        print(f"tcat-campaign check: {len(problems)} problem(s)", file=sys.stderr)
        return 1
    n_nb = len(committed_notebooks(root))
    print(f"{root.name}: record valid, {len(rec.pins(rec.load(root)))} pin(s) satisfied, {n_nb} committed notebook(s) clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
