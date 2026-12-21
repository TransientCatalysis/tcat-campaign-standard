"""The campaign record as manifest and lockfile.

A campaign repository carries ONE `campaign.json` at its root: the `campaign`
document of the data standard. Its `spokes` entries pin the identities the study
ran with -- `name`, contract `version`, source `digest` -- so "which code produced
this study" is answerable from the record, and `tcat-campaign check` fails when
the installed toolchain is not the pinned one. The pin's `name` is the
repository, which for a canonical tool implementation is also its command
(`tcat-fit`, `tcat-calibrate-ms`); a library pin names its repository
(`tcat-kinetics`) and is checked against the installed package, imported as the
pin's `import` when it has one (`discopt.doe`) and as the name with '-' -> '_'
otherwise.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

RECORD = "campaign.json"

#: What a pin's `name` may be. A tool pin's name is RUN (`<name> --version`), so a
#: name that is a path (`./pipeline/x`) or carries shell syntax would execute a file
#: the record chose. A repository / command name is lower-case words and hyphens.
PIN_NAME = re.compile(r"^[a-z][a-z0-9-]*$")


def load(root: Path) -> dict:
    path = Path(root) / RECORD
    if not path.exists():
        raise FileNotFoundError(f"{path}: a campaign carries its record at the repository root")
    return json.loads(path.read_text(encoding="utf-8"))


def save(root: Path, record: dict) -> None:
    (Path(root) / RECORD).write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def validation_problems(record: dict) -> list[str]:
    from tcat_data import validate_campaign

    report = validate_campaign(record)
    return [] if report.ok else [str(e) for e in report.errors]


def name_problems(record: dict) -> list[str]:
    """Every pin whose `name` is not a command name, by position."""
    problems = []
    for i, entry in enumerate(record.get("spokes", []) or []):
        if isinstance(entry, dict) and not PIN_NAME.match(str(entry.get("name", ""))):
            problems.append(f"spokes[{i}].name {entry.get('name')!r} is not a repository or command name "
                            f"(must match {PIN_NAME.pattern}); it is never executed")
    return problems


def pins(record: dict) -> list[dict]:
    """The object entries of `spokes`: what the campaign pins."""
    return [e for e in record.get("spokes", []) or [] if isinstance(e, dict)]


def tool_identity(command: str) -> str | None:
    """`<command> --version` as `<version>+<digest8>`, or None when the command does
    not answer in the contract's form (not installed, or pre-0.2.0).

    Only a command NAME is run, and only as `shutil.which` resolves it on PATH: the
    record is data, and a name that is a path would otherwise execute whatever file
    it points at."""
    from tcat_tool.sdk.identity import command_identity

    if not PIN_NAME.match(command):
        return None
    resolved = shutil.which(command)
    if resolved is None:
        return None
    return command_identity(resolved)


def library_identity(package: str, distribution: str | None = None) -> str | None:
    """`<version>+<digest8>` of an installed package, by IMPORT name (`tcat_kinetics`,
    `discopt.doe`), or None when it is not importable.

    The version is the package's own `__version__` literal when it declares one
    (every tcat package does). A plugin installed as a namespace subpackage often
    does not -- discopt.doe and discopt.mkm read theirs from the distribution
    metadata at import time -- so `distribution` names the installed distribution
    to ask instead; without it such a package would pin as 'unknown', which no
    schema accepts and no later install can match."""
    from tcat_data.spoke import normalised_source_digest, package_version
    from tcat_tool.sdk.identity import package_dir

    try:
        where = package_dir(package)
    except LookupError:
        return None
    version = package_version(where) or _distribution_version(distribution) or "unknown"
    return f"{version}+{normalised_source_digest(where)[0][:8]}"


def _distribution_version(distribution: str | None) -> str | None:
    from importlib.metadata import PackageNotFoundError, version

    if not distribution:
        return None
    try:
        return version(distribution)
    except PackageNotFoundError:
        return None


def import_name(pin: dict) -> str:
    """The Python import name a library pin is checked against.

    The pin's own `import` (schema 0.11.0) when it has one: a plugin installed as
    a namespace subpackage (discopt-doe is `discopt.doe`) has an import name that
    no rewriting of its repository name produces. Otherwise the name with '-' ->
    '_', which is every tcat library."""
    return pin.get("import") or pin["name"].replace("-", "_")


def split_identity(identity: str) -> tuple[str, str]:
    """`<version>+<digest>` -> (version, digest). Splits on the LAST '+', because
    the digest never carries one and a PEP 440 version with a local label does."""
    version, _, digest = identity.rpartition("+")
    return version, digest


def installed_identity(pin: dict) -> str | None:
    if pin.get("kind") == "library":
        return library_identity(import_name(pin), distribution=pin["name"])
    if pin.get("kind", "tool") == "tool":
        return tool_identity(pin["name"])
    return None  # a data spoke pins nothing checkable here


def pin_problems(record: dict) -> list[str]:
    """Every pin the installed toolchain does not satisfy, by name."""
    problems = []
    for pin in pins(record):
        if pin.get("kind") == "data":
            continue
        want = f"{pin.get('version', '?')}+{(pin.get('digest') or '')[:8]}"
        if not PIN_NAME.match(str(pin.get("name", ""))):
            continue                       # named by name_problems; never executed
        have = installed_identity(pin)
        if have is None:
            problems.append(f"{pin['name']}: pinned {want}, not installed (or does not answer --version)")
        elif not pin.get("digest"):
            problems.append(f"{pin['name']}: pinned without a digest; installed {have}. Run `tcat-campaign pin`.")
        elif split_identity(have)[0] != pin.get("version") or not split_identity(have)[1].startswith(pin["digest"][:8]):
            problems.append(f"{pin['name']}: pinned {want}, installed {have}")
    return problems


def current_pins(record: dict) -> list[dict]:
    """The record's pins re-read from the installed toolchain (data spokes untouched)."""
    out = []
    for pin in pins(record):
        if pin.get("kind") == "data":
            out.append(pin); continue
        have = installed_identity(pin)
        if have is None:
            raise LookupError(f"{pin['name']} is not installed; cannot pin it")
        version, digest = split_identity(have)
        # Rewrites version and digest only: everything else the pin says -- its
        # kind, its `import`, its notes -- is the record's, not the install's.
        out.append({**pin, "version": version, "digest": digest})
    return out


def repin(record: dict) -> dict:
    """The record with every tool and library pin set to the installed identity."""
    fresh = current_pins(record)
    strings = [e for e in record.get("spokes", []) or [] if isinstance(e, str)]
    return {**record, "spokes": strings + fresh}


def recorded_identity(tool: dict) -> str | None:
    """`<version>+<digest8>` as an ARTIFACT recorded it, or None for a record from
    before identities carried a digest (a manual deposit, or pre-contract-0.2.0)."""
    version, digest = tool.get("version"), tool.get("source_digest")
    return f"{version}+{digest[:8]}" if version and digest else None


def store_problems_at(record: dict, store_root, seeds: list | None = None,
                      held: set | None = None) -> list[str]:
    """`store_problems` against a LocalStore rooted at `store_root`.

    The convenience form, for a caller who has a path rather than a store -- which
    is every caller today, since `--store` is a directory.
    """
    from tcat_tool.sdk.store import LocalStore

    return store_problems(record, LocalStore(str(store_root)), seeds=seeds, held=held)


def store_problems(record: dict, store, seeds: list | None = None, held: set | None = None) -> list[str]:
    """Every artifact the record names, and everything those rest on, checked
    against the pins.

    The half `pin_problems` cannot see. That one asks "is the installed toolchain
    the pinned one?"; this asks "were the artifacts this study POINTS AT actually
    produced by it?" -- and the two can disagree. They did on 2026-09-09: the
    campaign's notebooks were re-executed on the pinned toolchain and passed,
    while `campaign.json` still named the artifacts from the run before the
    re-hash. `tcat-campaign check` was green and the study's own record pointed
    at superseded work. `tcat-diagram --campaign` found it, because rendering the
    lineage means resolving it.

    Needs a store, so it is skipped when none is given -- and the caller SAYS it
    was skipped rather than reporting a pass.

    Takes an `ArtifactStore`, not a path, and reads provenance through
    `stat(aid).provenance` rather than `LocalStore.provenance()`. Both matter: the
    concrete import was the one place in the tree where a second store backend
    would not have dropped in, and `local.py` marks `provenance()` among the
    methods "nothing that takes an ArtifactStore may call". `ArtifactMeta` has
    carried the record all along, so this needs no growth of a Protocol whose own
    docstring asks callers to resist adding to it.

    A SEED -- an input filling a seed role of its consumer, today `tcat-fit`'s
    anchor -- is an initial guess, not evidence. It must be present (it is an input,
    so the provenance names it), but neither its code nor its ancestry is held to
    the pins: where a computation started need not be reproducible, only recorded
    (PI, 2026-10-01). Each seed found is appended to `seeds` as a dict -- the seed,
    what it seeded, and its recorded tool and mint time -- for the caller to report.

    `held` is the set of `(name, identity)` pairs a held notebook ran on (schema
    0.7.0): an artifact recorded at one of them is accepted, because the record
    says, in `held`, that part of the study deliberately stays on that code.
    """
    from tcat_tool.declare import is_seed

    tool_pins = [p for p in pins(record) if p.get("kind", "tool") == "tool" and p.get("digest")]
    problems: list[str] = []
    seen: set[str] = set()
    seeds = seeds if seeds is not None else []

    def walk(aid: str, via: str) -> None:
        if aid in seen:
            return
        seen.add(aid)
        if not store.exists(aid):
            problems.append(f"{aid}: named by the record but not in {store!r}{via}")
            return
        provenance = store.stat(aid).provenance or {}
        tool = provenance.get("tool") or {}
        have = recorded_identity(tool)
        covering = [p for p in tool_pins if p["name"] in (tool.get("name"), tool.get("spoke"))]
        # Two ways an artifact used to pass by not being looked at: its tool is in
        # no pin, so there is nothing to compare it with; or its record carries no
        # source digest, so there is nothing to compare. Either way the lineage is
        # NOT AUDITABLE, and saying nothing read as "audited and fine".
        if not have:
            problems.append(f"{aid}: not auditable -- its record carries no tool source_digest (a manual "
                            f"deposit, or a tool from before contract 0.2.0){via}")
        elif not covering:
            problems.append(f"{aid}: not auditable -- produced by {tool.get('name') or '?'}"
                            f"{' (' + tool['spoke'] + ')' if tool.get('spoke') else ''}, which the campaign "
                            f"does not pin{via}. Pin it (`tcat-campaign pin` after adding it to `spokes`).")
        if have:
            for pin in covering:
                if pin["name"] not in (tool.get("name"), tool.get("spoke")):
                    continue
                want = f"{pin.get('version')}+{pin['digest'][:8]}"
                if have != want and (pin["name"], have) not in (held or set()):
                    problems.append(
                        f"{aid}: {pin['name']} recorded {have}; the campaign pins {want}{via} -- "
                        "re-run the study on the pinned toolchain and update the record's refs, or re-pin")
        for src in provenance.get("inputs") or []:
            src_prov = (store.stat(src).provenance or {}) if store.exists(src) else {}
            src_tool = src_prov.get("tool") or {}
            if is_seed(tool.get("name", ""), src_tool.get("name")):
                if not any(s["seed"] == src for s in seeds):
                    seeds.append({"seed": src, "seeds": aid, "tool": recorded_identity(src_tool) or "?",
                                  "tool_name": src_tool.get("name"), "created_at": src_prov.get("created_at")})
                continue
            walk(src, f" (via {aid})")

    for member in record.get("artifacts", []) or []:
        ref = str(member.get("ref", ""))
        if member.get("kind") == "external" or "/" in ref:
            continue
        walk(ref, "")
    for seed in seeds:                 # a seed that is also evidence elsewhere was audited there
        seed["audited"] = seed["seed"] in seen
    return problems
