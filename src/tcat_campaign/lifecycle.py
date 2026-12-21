"""Freezing a campaign, and holding a notebook (schema 0.7.0).

A campaign that tracks main has to be re-executed whenever a tool it pins moves,
because `tcat-campaign check` holds every exhibit to the pins. That is the right
rule while a study is being developed and the wrong one after: a published study
should stay what it was, a dormant one should not cost anything, and one expensive
notebook should not force a re-run of six hours because a refactor moved a digest.

Two recorded decisions relax it, and neither weakens what the check guarantees --
that every exhibit ran on exactly the code the record names:

freeze   the whole campaign is checked against its OWN pins, never main. Its
         environment lock (written here) says how to install that code again
         after main has moved on. The repin bot leaves it alone and reports
         drift instead. Unfreezing is a decision too, and a published study
         normally gets a new campaign rather than an unfreeze in place.
hold     one notebook, inside a campaign that still tracks main, is checked
         against the identities it last ran on instead of the pins. It must
         still have run on exactly those, so a hold can never hide a notebook
         that ran on something else; it is reported, never passed silently.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import subprocess
from pathlib import Path

from . import record as rec

ORG = "github.com/TransientCatalysis/"
#: The account the toolchain lives in. A campaign may live anywhere (a student's
#: own account, say); its first-party code is the toolchain plus whatever its own
#: account holds, and both are installed with the token (THREAT-MODEL.md section 3).
HOME_OWNER = "TransientCatalysis"
LOCK_NAME = "frozen-environment.txt"

#: The packages every campaign stands on that a campaign does not pin: the three
#: standards. A frozen campaign installs them at the commits it was frozen with,
#: because an old tool on a new hub is a combination nobody ever ran.
HUBS = ("tcat-data-standard", "tcat-tool-standard", "tcat-campaign-standard")

#: Paths a pull request may change in a frozen campaign without unfreezing it:
#: prose, licensing, and CI plumbing (Dependabot must still be able to bump an
#: action). Everything else is the study's science.
DOCS_ONLY = (re.compile(r"(^|/)[^/]+\.md$"), re.compile(r"^docs/"), re.compile(r"^LICENSE"),
             re.compile(r"^CITATION\.cff$"), re.compile(r"^\.github/"))

#: campaign.json fields a frozen campaign may still change: how it is described
#: and how much weight it carries, never what it computed or pinned.
RECORD_PROSE = ("title", "description", "notes", "milestone", "maturity")


class LifecycleError(RuntimeError):
    """A freeze/hold operation refused, with the reason a person needs."""


def today() -> str:
    return _dt.date.today().isoformat()


def is_frozen(record: dict) -> bool:
    return bool(record.get("freeze"))


def holds(record: dict) -> list[dict]:
    return list(record.get("held") or [])


def hold_for(record: dict, notebook: str) -> dict | None:
    return next((h for h in holds(record) if h["notebook"] == notebook), None)


def _current_schema(record: dict) -> dict:
    """Records written before 0.7.0 cannot carry `freeze`/`held`; move them up."""
    from tcat_data.schema import CURRENT_SCHEMA_VERSION

    def key(v):
        return tuple(int(x) for x in str(v).split("."))

    if key(record.get("schema_version", "0.0.0")) < key(CURRENT_SCHEMA_VERSION):
        record = {**record, "schema_version": CURRENT_SCHEMA_VERSION}
    return record


def _append_note(record: dict, line: str) -> dict:
    notes = (record.get("notes") or "").rstrip()
    return {**record, "notes": f"{notes}\n{line}".strip()}


# ---------------------------------------------------------------- hold / release

def pinned_identities(notebook: Path, record: dict) -> list[dict]:
    """The identities a notebook ran on, for each name the campaign pins.

    Refuses a notebook that records two identities for one pinned name: it ran on
    two versions of that code, and there is no single toolchain to hold it at.
    """
    from .cli import notebook_identities

    found = notebook_identities(notebook)
    tools = []
    for pin in rec.pins(record):
        if pin.get("kind") == "data" or pin["name"] not in found:
            continue
        seen = sorted(found[pin["name"]])
        if len(seen) > 1:
            raise LifecycleError(f"{notebook.name} ran {pin['name']} at {seen}; re-execute it on one "
                                 "toolchain before holding it")
        version, digest = rec.split_identity(seen[0])
        tools.append({"name": pin["name"], "version": version, "digest": digest})
    return tools


def hold(root: Path, notebook: str, reason: str, *, date: str | None = None) -> dict:
    from .cli import NotebookListingError, committed_notebooks, notebook_problems

    record = rec.load(root)
    if is_frozen(record):
        raise LifecycleError("the campaign is frozen; every notebook in it is already held at the pins")
    path = (Path(root) / notebook).resolve()
    rel = path.relative_to(Path(root).resolve()).as_posix()
    try:
        listed = committed_notebooks(Path(root))
    except NotebookListingError as exc:
        raise LifecycleError(str(exc)) from None
    if path not in {p.resolve() for p in listed}:
        raise LifecycleError(f"{rel} is not a committed notebook; commit the executed exhibit first")
    tools = pinned_identities(path, record)
    if not tools:
        raise LifecycleError(f"{rel} records no identity for anything the campaign pins, so there is "
                             "nothing to hold it at")
    # Hold a CLEAN exhibit only: the structural checks, without the pins (it is
    # being held precisely because it no longer matches them).
    broken = notebook_problems(path, pins=None)
    if broken:
        raise LifecycleError("; ".join(broken))
    entry = {"notebook": rel, "reason": reason, "date": date or today(), "tools": tools}
    others = [h for h in holds(record) if h["notebook"] != rel]
    record = _current_schema({**record, "held": others + [entry]})
    rec.save(root, record)
    return entry


def release(root: Path, notebook: str) -> dict:
    record = rec.load(root)
    rel = Path(notebook).as_posix()
    entry = hold_for(record, rel)
    if entry is None:
        raise LifecycleError(f"{rel} is not held")
    rest = [h for h in holds(record) if h["notebook"] != rel]
    record = {k: v for k, v in record.items() if k != "held"}
    if rest:
        record["held"] = rest
    rec.save(root, record)
    return entry


# ---------------------------------------------------------- the environment lock

def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def _direct_url(dist) -> dict:
    try:
        return json.loads(dist.read_text("direct_url.json") or "{}")
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _repo_of(dist) -> Path | None:
    """The working tree an EDITABLE install points at, or None."""
    from urllib.parse import unquote, urlparse

    info = _direct_url(dist)
    if (info.get("dir_info") or {}).get("editable") and info.get("url", "").startswith("file://"):
        # Percent-encoded (PEP 610): a path with a space in it arrives as %20.
        return Path(unquote(urlparse(info["url"]).path))
    return None


_GITHUB = re.compile(r"github\.com[/:]([A-Za-z0-9-]+)/([A-Za-z0-9._-]+?)(?:\.git)?(?:[/@#?]|$)")


def github_slug(url: str) -> tuple[str, str] | None:
    """(owner, repo) of a GitHub url in any form pip or git records -- https with
    or without a credential, ssh, `git+` prefixed, with or without a ref -- or None."""
    m = _GITHUB.search(url)
    return (m.group(1), m.group(2)) if m else None


def _source_slug(dist) -> tuple[str, str] | None:
    """Where an installed distribution's code lives on GitHub: the url pip
    recorded for a git install, the `origin` remote for an editable one.

    Read from the install, never assumed from the name: a `tcat-` package in a
    student's own account is not in the org, and a lock that said it was would
    point CI at a repository that does not exist.
    """
    info = _direct_url(dist)
    if info.get("vcs_info"):
        return github_slug(info.get("url", ""))
    repo = _repo_of(dist)
    if repo is not None:
        try:
            return github_slug(_git(repo, "remote", "get-url", "origin"))
        except subprocess.CalledProcessError:
            return None
    return None


def campaign_owner(root: Path) -> str | None:
    """The account a campaign's own repository lives in, from its `origin`."""
    try:
        slug = github_slug(_git(Path(root), "remote", "get-url", "origin"))
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    return slug[0] if slug else None


def _on_origin_main(repo: Path, commit: str) -> bool:
    try:
        subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", commit, "origin/main"],
                       check=True, capture_output=True)
        return True
    except subprocess.CalledProcessError:
        return False


def source_is_dirty(repo: Path) -> bool:
    """Uncommitted changes to a package's source: a modified tracked file under
    `src/` or `pyproject.toml`, or an UNTRACKED `*.py` under `src/`.

    The untracked case counts because a new module a package imports is code that
    ran and that no commit holds; a lock naming the commit could not reinstall it.
    Other untracked files (scratch notes, data) do not change what the package runs.
    The same rule as the tool SDK's `git_sha`.
    """
    out = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=all",
                          "--", "src", "pyproject.toml"], capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        if not line.strip():
            continue
        if not line.startswith("??"):
            return True
        if line[3:].strip().strip('"').endswith(".py"):
            return True
    return False


def tree_commit(repo: Path, name: str) -> str:
    """The commit an EDITABLE package's working tree is at, if anyone else can install it.

    `freeze` has already passed `check`, so the installed code IS the pinned code;
    all the lock needs is where that code lives. A tool's pin is not looked up in
    its fingerprint index, because a tool's identity combines its own source digest
    with its libraries' and the index records only the former. CI re-verifies the
    pins after installing the lock, so a wrong commit fails there, loudly.
    """
    if source_is_dirty(repo):
        raise LifecycleError(f"{name}: {repo} has uncommitted changes to its source; freeze from a clean tree")
    head = _git(repo, "rev-parse", "HEAD")
    if not _on_origin_main(repo, head):
        raise LifecycleError(f"{name}: {repo} is at {head[:8]}, which is not on origin/main; push or "
                             "check out main first, or nobody else can install it")
    return head


def _org_commit(dist) -> str:
    try:
        return _org_commit_unchecked(dist)
    except subprocess.CalledProcessError as exc:
        raise LifecycleError(f"{dist.metadata['Name']}: `{' '.join(exc.cmd[3:])}` failed in {exc.cmd[2]}: "
                             f"{(exc.stderr or '').strip()}") from exc


def _org_commit_unchecked(dist) -> str:
    name = dist.metadata["Name"]
    vcs = _direct_url(dist).get("vcs_info") or {}
    if vcs.get("commit_id"):
        return vcs["commit_id"]          # installed from git: pip recorded the commit
    repo = _repo_of(dist)
    if repo is None:
        raise LifecycleError(f"{name} is installed neither from git nor editable, so its commit is unknown")
    _git(repo, "fetch", "-q", "origin")
    return tree_commit(repo, name)


def _closure(start: list[str]):
    """Installed distributions reachable from `start` through their requirements,
    with the environment marker each was reached under (None = unconditional).

    An extra's requirement is followed only when that package is installed: the
    question is what this environment ran, not everything a package could pull in.
    """
    from importlib import metadata

    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    seen: dict[str, tuple[object, str | None]] = {}
    queue = [(n, None) for n in start]
    while queue:
        name, marker = queue.pop()
        key = canonicalize_name(name)
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        if key in seen:
            if seen[key][1] is not None and marker is None:
                seen[key] = (dist, None)
            continue
        seen[key] = (dist, marker)
        for raw in dist.requires or []:
            req = Requirement(raw)
            m = str(req.marker) if req.marker else None
            if m and "extra" in m:
                m = None          # followed only if installed (the distribution lookup decides)
            elif req.marker and not req.marker.evaluate():
                continue
            queue.append((req.name, m))
    return seen


def lock_lines(record: dict, campaign_package: str | None, owners: tuple[str, ...] = (HOME_OWNER,)) -> list[str]:
    """Requirement lines that reinstall exactly what this campaign ran on.

    First-party packages -- those whose code lives in one of `owners` (the
    toolchain's org, plus the campaign's own account) -- at the commit each was
    installed from, at the repository it was installed from (freeze has just
    checked that the installed code is the pinned code); every third-party
    distribution in the closure at its installed version.
    """
    from packaging.utils import canonicalize_name

    pins = {canonicalize_name(p["name"]): p for p in rec.pins(record) if p.get("kind") in ("tool", "library")}
    start = list(HUBS) + [p["name"] for p in pins.values()] + ([campaign_package] if campaign_package else [])
    org, third = [], []
    for key, (dist, marker) in sorted(_closure(start).items()):
        name = dist.metadata["Name"]
        if campaign_package and key == canonicalize_name(campaign_package):
            continue                      # the campaign itself is installed from its own checkout
        suffix = f"; {marker}" if marker else ""
        info = _direct_url(dist)
        url = info.get("url", "")
        slug = _source_slug(dist)
        if slug is None and key.startswith("tcat-"):
            slug = (HOME_OWNER, name)     # a wheel or a plain install: the org is the only home it has
        if slug is not None and slug[0].lower() in {o.lower() for o in owners}:   # GitHub names ignore case
            commit = _org_commit(dist)
            org.append(f"{name} @ git+https://github.com/{slug[0]}/{slug[1]}.git@{commit}{suffix}")
        elif (info.get("vcs_info") or {}).get("commit_id"):
            third.append(f"{name} @ git+{url}@{info['vcs_info']['commit_id']}{suffix}")
        else:
            third.append(f"{name}=={dist.version}{suffix}")
    return org + third


def write_lock(root: Path, record: dict) -> str:
    package = None
    pyproject = Path(root) / "pyproject.toml"
    if pyproject.exists():
        import tomllib

        package = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("project", {}).get("name")
    owner = campaign_owner(root)
    owners = (HOME_OWNER,) + ((owner,) if owner and owner.lower() != HOME_OWNER.lower() else ())
    lines = lock_lines(record, package, owners)
    header = [
        f"# GENERATED by `tcat-campaign freeze` on {today()}. Do not edit by hand.",
        "# Reinstalls the code this frozen campaign ran on. Lines naming "
        + " or ".join(f"github.com/{o}/" for o in owners) + " are first-party",
        "# and may be private: CI installs them with --no-deps in the step that holds the token;",
        "# every other line is installed first, in a step that holds no credential",
        "# (THREAT-MODEL.md section 3).",
    ]
    (Path(root) / LOCK_NAME).write_text("\n".join(header + lines) + "\n", encoding="utf-8")
    return LOCK_NAME


# ------------------------------------------------------------ freeze / unfreeze

def freeze(root: Path, reason: str, *, status: str = "complete", by: str | None = None,
           date: str | None = None, store: str | None = None) -> dict:
    """Freeze a campaign that is consistent with its pins right now.

    With `store`, the record's artifacts and their lineage are audited against the
    pins first (the same audit `tcat-campaign check --store` runs), so a campaign
    whose notebooks match the pins while its refs point at superseded work is
    refused. Without one that audit cannot run; the CLI says so on stderr.
    """
    from .cli import check

    record = rec.load(root)
    if is_frozen(record):
        raise LifecycleError(f"already frozen on {record['freeze']['date']}: {record['freeze']['reason']}")
    if status not in ("complete", "abandoned"):
        raise LifecycleError("a frozen campaign is complete or abandoned; a study still moving has no "
                             "single toolchain to freeze at")
    if holds(record):
        raise LifecycleError("release every held notebook first (re-executing it on the pins): a frozen "
                             "campaign has ONE toolchain, so a hold inside it would be a second")
    problems = check(Path(root), store=store)
    if problems:
        raise LifecycleError("freeze only a campaign that passes `tcat-campaign check` on its pins:\n  "
                             + "\n  ".join(problems))
    environment = write_lock(root, record)
    block = {"date": date or today(), "reason": reason, "environment": environment}
    if by:
        block["by"] = by
    record = _current_schema({**record, "status": status, "freeze": block})
    rec.save(root, record)
    return block


def unfreeze(root: Path, reason: str, *, in_place: bool = False, date: str | None = None) -> dict:
    record = rec.load(root)
    if not is_frozen(record):
        raise LifecycleError("the campaign is not frozen")
    rung = (record.get("maturity") or {}).get("rung")
    if rung == "published" and not in_place:
        raise LifecycleError(
            "this campaign is PUBLISHED, so it normally stays as published: start a new campaign that "
            "reuses its artifacts, and mark this one superseded when the new one is published. If it "
            "really must change in place, pass --in-place and say why in --reason.")
    was = record["freeze"]
    environment = Path(root) / was["environment"]
    if environment.exists():
        environment.unlink()       # describes a toolchain the campaign no longer claims
    record = {k: v for k, v in record.items() if k != "freeze"}
    record = _append_note({**record, "status": "active"},
                          f"Unfrozen {date or today()}: {reason} (frozen {was['date']}: {was['reason']}).")
    rec.save(root, record)
    return was


# -------------------------------------------------------------- frozen PR rule

def _changed_files(root: Path, base: str) -> list[str]:
    out = _git(Path(root), "diff", "--name-only", base, "HEAD")
    return [line for line in out.splitlines() if line]


def _science(record: dict) -> dict:
    return {k: v for k, v in record.items() if k not in RECORD_PROSE}


def frozen_diff_problems(root: Path, base: str = "HEAD^1") -> list[str]:
    """What a change to a FROZEN campaign may not touch.

    Applies only when the campaign was frozen at `base` and still is: the PR that
    freezes it and the PR that unfreezes it both change the science legitimately,
    and both are visible in review as a change to `freeze`.
    """
    # Two different reasons `git show` can fail, with opposite answers. A base that
    # does not resolve (a shallow clone, a typo, no parent commit) means nothing was
    # compared, which must FAIL: it used to read as "no frozen-campaign problems".
    # A record absent at a base that does resolve means the campaign did not exist
    # there, so it was not frozen there, and there is nothing to enforce.
    resolved = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}"],
                              capture_output=True, text=True)
    if resolved.returncode != 0:
        return [f"--base {base}: does not resolve to a commit in {Path(root).name}, so the change could not be "
                "compared with it (a shallow checkout needs `fetch-depth: 2` or more)"]
    shown = subprocess.run(["git", "-C", str(root), "show", f"{base}:{rec.RECORD}"], capture_output=True, text=True)
    if shown.returncode != 0:
        return []                      # no record at the base: not frozen there
    try:
        before = json.loads(shown.stdout)
    except json.JSONDecodeError as exc:
        return [f"{rec.RECORD} at {base}: is not valid JSON ({exc}), so whether it was frozen there is unknown"]
    after = rec.load(root)
    if not (is_frozen(before) and is_frozen(after)):
        return []
    problems = []
    for path in _changed_files(root, base):
        if path == rec.RECORD:
            if _science(before) != _science(after):
                problems.append(f"{path}: changes what a frozen campaign computed or pinned")
        elif not any(p.search(path) for p in DOCS_ONLY):
            problems.append(f"{path}: part of the study's science")
    if problems:
        f = after["freeze"]
        problems.append(f"this campaign is frozen ({f['date']}: {f['reason']}). Unfreeze it in this PR with "
                        "`tcat-campaign unfreeze --reason \"...\"`, or start a new campaign.")
    return problems


# ----------------------------------------------------------------------- drift

def drift_lines(record: dict) -> list[str]:
    """For a frozen campaign: which pinned code has since moved on main.

    Informational. The installed toolchain is main's (the repin job installs it);
    a moved identity is a fix or change the frozen study does not have, which is
    worth knowing and never a failure.
    """
    lines = []
    for pin in rec.pins(record):
        if pin.get("kind") == "data":
            continue
        want = f"{pin.get('version')}+{(pin.get('digest') or '')[:8]}"
        have = rec.installed_identity(pin)
        if have is None:
            lines.append(f"- `{pin['name']}`: pinned {want}; not installable from main any more")
        elif have != want:
            lines.append(f"- `{pin['name']}`: pinned {want}; main is now {have}")
    return lines
