"""Author `tutorial_02_the_shape.ipynb` from source, then execute it.

Part 2 of the project tutorial: why the project is shaped the way it is. Part 1
showed what the pipeline DOES; this one explains the structure around it -- three
symmetric standards, four kinds of repository, identity from the source, what gets
hashed, and the five state fields that look alike and are not.

Everything here is DEMONSTRATED rather than asserted: the "no standard holds what
it defines" rule is proved by listing which repository implements which tool, not
by quoting a sentence about it.

Runs anywhere the three standards are installed. No credentials, no data.

    python examples/build_tutorial_02.py
    python examples/build_tutorial_02.py --no-execute
"""

from __future__ import annotations

from tcat_campaign.notebook import Notebook

nb = Notebook(__file__, "tutorial_02_the_shape.ipynb", min_cells=27, min_markdown=17)

nb.md("""
# How this works, part 2: why it is shaped like this

**Before this:** [part 1](tutorial_01_the_pipeline.ipynb), which built a pipeline
and broke a calibration on purpose.

Part 1 showed what the machine does. This one is about the structure around it —
the decisions that look like bureaucracy until the day they save you.

Nothing here is asserted. Every claim is checked in a cell, because a tutorial
that says *"the standards hold no implementations"* is worth much less than one
that lists them and shows there are none.

**Twenty minutes. Runs anywhere; no data, no credentials.**
""")

nb.code("""
import contextlib, io, json, sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
import worked_example as we
from tcat_tool import cli

def tools_cli(*argv):
    \"\"\"Run `tcat-tools` in-process and return what it printed.\"\"\"
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        cli.tools_main(list(argv))
    return buf.getvalue().strip()

print(tools_cli("list"))
""")

# ======================================================================
nb.md("""
---
## 1. Three standards, and none holds what it defines

```
       tcat-data-standard                          tcat-tool-standard
         a valid RECORD                               a valid TOOL
                │                                           │
                ▼                                           ▼
           data spokes                                 tool spokes
       your measurements,                             your methods,
         any granularity                              one CLI each
                │                                           │
                └───────────────► campaigns ◄───────────────┘
                           data × tools → science
                       campaign.json pins what it ran
```

Two mirrored halves. **The top is the part that must not move; the bottom is the part that is
yours; campaigns are where they meet** — and that join is what decouples methods from science,
because a method is written once and reused, while a study records which methods it combined
with which data. The same drawing is on the org's front page and in
`tcat-tool-standard/ARCHITECTURE.md`, which keeps a detailed version beside it.

There are three standard repositories, and they are deliberately symmetric:

| | Defines | Where the thing itself lives |
|---|---|---|
| `tcat-data-standard` | what a valid **record** is | data **spokes** |
| `tcat-tool-standard` | what a valid **tool** is | tool **spokes** — one CLI each |
| `tcat-campaign-standard` | what a valid **study** is | **campaigns** |

That looks like an odd way round until you ask what happens otherwise. **A
standard that accumulates the thing it defines becomes the place everyone edits**
— and then it is no longer stable enough for three institutions to build against,
which is the only job a standard has.

Check it rather than believe it. Every declared tool names the repository that
implements it:
""")

nb.code("""
from tcat_tool.declare import tool, tools

by_repo = {}
for name in sorted(tools()):
    for impl in tool(name).get("implementations", []):
        by_repo.setdefault(impl["spoke"], []).append(name)

for repo, names in sorted(by_repo.items()):
    print(f"{repo:24} {len(names)}  {', '.join(names)}")
""")

nb.md("""
Read the left column. Every tool with science in it — the fitter, the design
criterion, the calibration chain, the ingest, the spec register, the report — is
**its own repository**, named after the declared tool it implements. The tool
standard implements three, and all three are **infrastructure**:
`tcat-provenance` walks a chain, `tcat-store` inspects the cache,
`tcat-diagram` draws what provenance already recorded. No chemistry, no fitting
method, no sensor model.

Read that as *one repository per implementation*, not one per method — the two
come apart as soon as a project grows, and the difference is the whole answer to
"where does the next thing go?":

| A new… | goes in | example |
|---|---|---|
| **method**, same inputs and outputs | a **capability value** — a registry name, hashed into ids | `--param criterion=max-discrimination` beside `ds-optimal`, from one `tcat-design` |
| **instrument or owner**, same interface | a **second implementation** of the same declared tool | `tcat-calibrate-ir` beside `tcat-calibrate-ms`; both implement `tcat-calibrate` |
| **shared computation** | a **library** the tools import | `tcat-kinetics` under the fitter, the designer and the solver |
| **interface** — different inputs or a different output kind | a **new declared tool** | `tcat-solve` emits a trajectory where `tcat-fit` emits a model |

So the calibration tool does not become a monolith as IR, XAS and other MS
benches arrive: each is a repository owned by whoever owns the bench, all
implementing one interface, and a fit downstream consumes any of them without
knowing which — while provenance records exactly which, because the
implementations have different identities. `ARCHITECTURE.md`, "Growing: four
levers, cheapest first", has the deciding questions and what each lever costs.

That is enforced, not encouraged:
""")

nb.code("""
# tcat-tool-standard/tests/test_declarations.py::test_the_hub_implements_only_infrastructure
hub = {n for n in tools()
       if any(i["spoke"] == "tcat-tool-standard" for i in tool(n).get("implementations", []))}
print("implemented by the tool standard:", sorted(hub))
print("\\nadding a fourth is a deliberate act -- the test is an equality, not a subset,")
print("so it fails in BOTH directions and somebody has to argue for the change.")
""")

nb.md("""
The same rule runs on the other two sides: `tcat-data-standard` holds its schemas,
a validator, and **zero measurements**; `tcat-campaign-standard` holds
the notebook kit, the claim register, `tcat-campaign check`, and **zero science**
— this notebook runs toy tools on synthetic data precisely so that stays true.

There is one dependency arrow and it never reverses:
`tcat-campaign-standard` → `tcat-tool-standard` → `tcat-data-standard`. If a
tool feature seems to need a schema change, that is evidence the schema is wrong
— not that the boundary should move.
""")

# ======================================================================
nb.md("""
---
## 2. Four kinds of repository

Everything in the org is one of these, and the kind decides what its identity is:

| Kind | Holds | Its identity |
|---|---|---|
| **data spoke** | data, manifests, instrument converters — any granularity | per record: checksums |
| **library** | code several tools import; mints nothing (`tcat-kinetics`: mechanisms, integrators, transport) | `name@version+digest`, folded into every tool that declares it |
| **tool spoke** | *one* CLI, one package, one owner (`tcat-fit`, `tcat-calibrate-ms`, …) | `name@version+digest` |
| **campaign** | a study: specs, pipelines, notebooks, and a `campaign.json` that pins the tool identities it ran with | the pins |

**Tools mint artifacts; libraries compute; campaigns combine.** A campaign
implements no tool — if one finds itself writing a fitter, that code is a tool
spoke and the campaign depends on it. A library mints nothing — if it did, its
artifacts would have no CLI to be replayed through.

**Granularity is yours on the data side.** One spoke per lab, per student, per
campaign, per instrument, or a monorepo holding several. Nobody has to decide in
advance, because the registry records which spoke holds what — so re-carving
later is a metadata update rather than a migration. The one shape worth
avoiding is one repository per dataset: a repository is a unit of review and
access control, and neither of those varies per dataset.

**A tool spoke is one CLI, deliberately.** A fitting tool is used across
projects and has to be one thing with one identity; a calibration chain belongs
to the lab that owns the instrument. Neither fact survives a repository that
holds both — which is how this project started, and why it stopped.

> **If you are at the bench:** you do not have to reorganise anything. Your files
> stay where they are and keep the names they have. A spoke describes them.
>
> **If you write the code:** an unconnected `sandbox/` directory is a legitimate
> finished state. Connecting before the interface is obvious means guessing it,
> and a guessed interface is expensive precisely because it looks finished.
""")

# ======================================================================
nb.md("""
---
## 3. Identity comes from the source

Part 1 showed a tool's identity, `<version>+<digest8>`. Here is why it is built
that way, because the first version of this framework did it differently and it
failed in one week in both possible directions.

The **version** is the *contract* version: a semver a human bumps only when the
invocable surface changes — a new hashed parameter, a new accepted value, a
renamed artifact kind. The **digest** is computed when the tool runs, over the
tool's own source with docstrings and comments stripped, combined with the same
digest of every library the tool declares. Look at the two halves on a toy tool:
""")

nb.code("""
ident = we.FIT.identity
print("tool_version    ", we.FIT.tool_version)
print("contract version", we.FIT.version)
print("source digest   ", ident.digest[:16], "...")
print("libraries       ", ident.libraries_record() or "(a toy declares none; tcat-fit declares tcat_kinetics)")
""")

nb.md("""
Four consequences, each of which fixed a real failure:

- **a bug fix moves the identity on its own** — nobody has to remember a bump,
  and an edited checkout at an unbumped version can no longer mint ids that claim
  to be the committed code's;
- **a comment or docstring edit moves nothing** — a rule that re-hashed every
  artifact on a typo would be switched off within a week;
- **two checkouts with different source cannot mint one id** — two sessions in one
  working tree once forked a store 30 artifacts to 1 under one version string;
- **a library change re-hashes exactly the tools that declare it** — and only
  those, because the digest folds into theirs.

The digest is over normalised *text*, not a parsed syntax tree: the same source
parsed by Python 3.11 and 3.12 dumped to two different trees, which would have
given one tool two identities depending on who ran it. That is the kind of hole
this design exists to close, and it was found by CI the day the identity landed.

A campaign **pins** these identities in its `campaign.json`, and
`tcat-campaign check` refuses when the installed toolchain is not the pinned one
— part 3 shows it.
""")

# ======================================================================
nb.md("""
---
## 4. What gets hashed — the one thing that fails silently

Part 1 showed caching falling out of ids being derived from inputs. Here is the
other edge of that.

**If a parameter changes the answer but is not part of the id, the store returns
a stale artifact under an id that looks correct.** Silently. Forever. At every
institution. Nothing else in this design fails that badly, because nothing else
fails without an error.

So each tool declares which parameters are hashed, and the declaration is the
reviewable artifact:
""")

nb.code("""
decl = tool("tcat-fit")
print("tcat-fit —", decl["summary"], "\\n")
for p in decl["parameters"]:
    mark = "HASHED  " if p.get("hashed") else "not     "
    print(f"  {mark}{p['name']:16} {p.get('description','')[:74]}")
""")

nb.md("""
Look at what is *not* hashed and why. A parameter excluded from the id is a claim
that it cannot change the answer — and that claim is in the declaration where
somebody can disagree with it in review, rather than buried in an
implementation where nobody will ever see it.

`tcat-conform` checks the common cases mechanically: it runs a real command and
inspects its behaviour, never imports it. Which is why a MATLAB or Rust tool is
checked exactly like a Python one.
""")

# ======================================================================
nb.md("""
---
## 5. Capability registries: the shared vocabulary

Some *names* are hashed into artifact ids — a model name, an interpolation rule,
a solver, a design criterion. Those live in registries in the tool standard:
""")

nb.code("""
print(tools_cli("capabilities"))
""")

nb.md("""
This is the one non-optional process in the project, and it is not bureaucracy.

`--param model=microkinetic` becomes part of an artifact's identity. If two tools
independently mint the same name for different procedures, two different
computations collide on one id and **the store serves the wrong bytes with no
error anywhere.** A small pull request prevents an unfixable class of bug.

**But a registry is for a shared vocabulary — few, stable, the same everywhere.**
A *mechanism* is not that: mechanisms are combinatorially many, they are
generated by discovery, and comparing them is the science. Naming one in a
registry would put a pull request in front of every hypothesis.

So a mechanism is a **`model-spec` artifact** instead, passed to `tcat-fit` as
input 0 — exactly as part 1's toy fit took it — while `model=microkinetic` names only
the family. Switching mechanism is `--in <other id>`, not a standards change. The
registry still lists `lh-two-site`, as `deprecated` with `superseded_by:
microkinetic`: it was a mechanism registered as a name, which is the mistake this
rule records. A deprecated name is never deleted, because artifacts that recorded
it must keep meaning what they meant.
""")

nb.code("""
from tcat_tool.declare import capability
models = {v["name"]: v for v in capability("models")["entries"]}
for name in ("microkinetic", "lh-two-site"):
    v = models[name]
    print(f"{name:14} {v['status']:11} superseded_by={v.get('superseded_by', '-')}")
""")

nb.code("""
specs = sorted(we.STANDARD_EXAMPLES.glob("model-spec-*.json"))
print(f"{len(specs)} mechanism specifications ship as EXAMPLES, not registry entries:\\n")
for s in specs[:6]:
    d = json.loads(s.read_text())
    print(f"  {d['spec_id']:34} {d.get('name','')}")
print("  ...")
""")

# ======================================================================
nb.md("""
---
## 6. Five fields that look alike and are not

This is the part people get wrong, and the cost of getting it wrong is a record
that says something you did not mean.

| Field | The question it answers |
|---|---|
| `status` | **Is this observation sound?** `ok` / `flagged` / `failed` |
| `access_status` | **Who may see it?** `internal` / `staged` / `public` |
| `autonomy_level` | **How human-gated was the process?** `A0`–`A5` |
| `campaign.status` / `publication.status` | **Where is this STUDY, or this PAPER, in its life?** |
| `maturity` | **How much weight may someone else put on this?** |

They vary **independently**, and every 2×2 has all four cells populated in
practice:

- a `failed` run can be `reviewed` — a well-documented failure is a valuable,
  mature record, and it is what the exclusion table at manuscript time is built
  from;
- a `public` record can be `sandbox` — scratch attached to a preprint;
- an `A0` record written entirely by hand is not thereby checked, and an `A4`
  record is not thereby unreliable.

That last one matters most. Folding `autonomy_level` into `maturity` would let
*"a human did it"* launder itself into *"a human checked it"*, and those are
different claims.
""")

# ======================================================================
nb.md("""
---
## 7. The maturity ladder, and where a human becomes answerable

Four ordered rungs and one terminal state:
""")

nb.code("""
from tcat_data.schema import schema_dir
defs = json.loads((schema_dir() / "defs" / "common.schema.json").read_text())["$defs"]
print("rungs:", defs["maturity_rung"]["enum"], "\\n")

for line in defs["maturity_rung"]["description"].split("\\n\\n")[1:6]:
    print("•", line.strip().replace("\\n", " ")[:300], "\\n")
""")

nb.md("""
The line that matters is between `working` and `reviewed`:

> **Below `reviewed`, a record may be entirely agent-generated with nobody
> claiming it is right. At `reviewed` and above, a named human is claiming it.**

Agent-generated work is not something to hide — `sandbox` and `working` exist to
describe it honestly. What would be a problem is agent-generated work arriving
somewhere it *looks* vouched for without anyone having vouched.

So the criterion is **accountability, not independence**: the reviewer should be
one of the record's own stewards, and a sole steward vetting their own work is
the intended case. What is being asserted is not *"somebody else agreed"* but
*"I am answerable for this"* — which is what a signature is.

Watch the validator hold that line:
""")

nb.code("""
from tcat_data import validate

base = {"schema_version": "0.2.0", "sample_id": "DEMO-1", "status": "ok",
        "access_status": "internal", "license": "CC-BY-4.0"}

def show(label, maturity):
    r = validate({**base, "maturity": maturity}, "sample", version="0.2.0")
    verdict = "accepted" if r.ok else "REFUSED"
    human = [p.message for p in r.errors if "orcid" in p.message or "rung" in p.message]
    detail = (human[0] if human else (r.errors[0].message if r.errors else ""))[:96]
    print(f"{label:34} {verdict:9} {detail}")

show("no claim at all", {"rung": "sandbox"})
show("claims reviewed, names nobody", {"rung": "reviewed"})
show("reviewer with only a name", {"rung": "reviewed", "reviewed_on": "2026-09-02",
     "review_scope": "x" * 40, "reviewed_by": {"name": "A Person"}})
show("reviewer who can be found", {"rung": "reviewed", "reviewed_on": "2026-09-02",
     "review_scope": "re-derived the mole fractions from the raw counts",
     "reviewed_by": {"name": "A Person", "orcid": "0000-0002-1825-0097"}})
""")

nb.md("""
A reviewer named only by a string is refused. People change institutions and
share names, and **a review attributed to someone nobody can resolve is a review
nobody can ask about.**

Note also that `review_scope` has a minimum length. A name is easy to type; a
sentence saying *what was checked, against what* is what makes the signature
auditable in eighteen months.
""")

# ======================================================================
nb.md("""
---
## 8. Where the rules live

Three rulebooks, one per standard, and one map. They are reference rather than
tutorial:

| | |
|---|---|
| `tcat-data-standard/STANDARD.md` | what a valid record is |
| `tcat-tool-standard/CONTRACT.md` | what a valid tool is |
| `tcat-campaign-standard/CAMPAIGN.md` | what a valid study is |
| `tcat-tool-standard/ARCHITECTURE.md` | the four kinds, the identity rule, and the picture |

The two older rulebooks are organised as numbered sections tagged `[FIXED]` or
`[ADAPTABLE]`: `[FIXED]` cannot be overridden locally and changing one is a major
version; `[ADAPTABLE]` is a default a lab may diverge from, in writing.

**Every rule states the failure it prevents, not just the requirement.** That is
deliberate — the reason is the part that gets lost, and it is what stops someone
"simplifying" a load-bearing constraint eighteen months later.

Which means: read them **when you hit a rule**, not before. Nobody needs any of
them to make a spoke.
""")

nb.md("""
---
## What you just saw

| | |
|---|---|
| **No standard holds what it defines** | so the thing three institutions build against stays stable |
| **Four kinds of repository** | data spokes of any shape; libraries that mint nothing; tool spokes of one CLI; campaigns that implement no tool |
| **Identity comes from the source** | a bug fix re-hashes on its own; two different checkouts cannot mint one id |
| **Every output-affecting parameter is hashed** | the one failure mode with no error anywhere |
| **Registries hold vocabulary, not research objects** | a mechanism is an artifact, so comparing two is `--in`, not a pull request |
| **Five state fields, all independent** | and folding any two together loses a distinction somebody needs |
| **`reviewed` is where a human becomes answerable** | below it, nobody is claiming the work is right |

## Next

**[Part 3](tutorial_03_make_a_spoke.ipynb)** — make one of each kind, and watch the
tooling write the parts you would otherwise hand-edit.

---

*Generated by `examples/build_tutorial_02.py` in `tcat-campaign-standard`. Edit that, not this notebook.*
""")

if __name__ == "__main__":
    nb.main()
