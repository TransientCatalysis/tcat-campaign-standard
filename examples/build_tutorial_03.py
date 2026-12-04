"""Author `tutorial_03_make_a_spoke.ipynb` from source, then execute it.

Part 3 of the project tutorial: make one repository of each kind -- a data
spoke, a tool spoke, a campaign -- with one command each, and watch the tooling
write the parts you would otherwise hand-edit.

Runs anywhere the three standards are installed: the skeletons ship inside them,
so no template repository and no org access is needed. Everything happens in a
temporary directory.

    python examples/build_tutorial_03.py
    python examples/build_tutorial_03.py --no-execute
"""

from __future__ import annotations

from tcat_campaign.notebook import Notebook

nb = Notebook(__file__, "tutorial_03_make_a_spoke.ipynb", min_cells=32, min_markdown=19)

nb.md("""
# How this works, part 3: make one of each

**Before this:** [part 1](tutorial_01_the_pipeline.ipynb) (what the pipeline
does) and [part 2](tutorial_02_the_shape.ipynb) (why it is shaped that way).

This part is short, because making a repository is short. **One command per
kind** — `tcat-spoke init --kind data`, `--kind tool`, `--kind campaign` — and the
things people used to hand-edit get written for you: the skeleton itself, the
manifest, a CODEOWNERS, a CITATION.cff, the package renamed after your spoke, a
fingerprint index.

There is no template repository to clone. Each standard ships the skeleton for
the kind it defines, so what you start from is exactly what the *installed*
standard says it should be — a skeleton kept apart from its standard drifts, and
one shipped inside it cannot.

We make all three here in a temporary directory so you can watch.

> **Two routes, and the second one is not a lesser one.** You can read the commands
> below and run them yourself, or you can hand the whole job to a coding agent and
> never type a line of code. **[Section 4](#agentic) is written for the second
> reader** — someone who skimmed parts 1 and 2 in a browser, wants a spoke today,
> and does not know how git works. It assumes nothing. The sections before it are
> still worth a skim, because they show you what the agent's output should look
> like, which is what makes it checkable.
""")

nb.code("""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

from tcat_data import spoke, validate
from tcat_data.spoke_cli import main as tcat_spoke

# Work inside a throwaway directory, with paths relative to it, so what the
# commands print is the layout rather than this machine's temp path.
home = Path.cwd()
scratch = Path(tempfile.mkdtemp(prefix="tutorial-"))
os.chdir(scratch)
print("working in a temporary directory:", scratch.name)

def tree(root, limit=40):
    paths = sorted(p.relative_to(root) for p in root.rglob("*") if p.is_file() and ".git/" not in str(p))
    for p in paths[:limit]:
        print("  ", p)
    if len(paths) > limit:
        print(f"   ... {len(paths) - limit} more")
""")

# ======================================================================
nb.md("""
---
## 1. A data spoke

The one file a data spoke must have is `.tcat-spoke.json`: which standard version
the manifest is written against, what kind of spoke this is, and — the part with
consequences — **who is answerable for it**.

Normally `tcat-spoke init` asks these questions interactively. Here we answer
them in a file, which is also how you would drive it from a script or hand it to
an agent.
""")

nb.code("""
answers = {
    "standard_version": "0.3.0",
    "spoke_id": "example-prbs-lab",
    "kind": "data",
    "name": "Example lab, PRBS reactor campaigns",
    "granularity": "campaign",
    "stewards": [
        {"name": "A Maintainer", "institution": "Example University",
         "role": "data_steward", "github": "a-maintainer",
         "orcid": "0000-0002-1825-0097", "credit_roles": ["data-curation"]},
        {"name": "An Instrument Owner", "institution": "Example University",
         "role": "instrument_owner", "github": "an-instrument-owner",
         "orcid": "0000-0002-1825-0098"},
    ],
    "maturity": {"rung": "sandbox"},
    "layout": {"calibration": ["calibrations"]},
}
Path("answers.json").write_text(json.dumps(answers, indent=2))

data_spoke = Path("example-prbs-lab")
rc = tcat_spoke(["init", str(data_spoke), "--kind", "data", "--answers", "answers.json"])
print("\\nexit code:", rc)
""")

nb.md("""
Two of those answers are worth pausing on.

**`stewards` is the only block with a consequence outside the validator.**
`.github/CODEOWNERS` is generated from it, so a GitHub handle here becomes a real
review permission and a typo becomes a wrong one. `instrument_owner` is
load-bearing: a calibration change is that person's review, and the review is
worthless if nobody knows who they are.

**`maturity: sandbox` is the honest answer** when you are starting, and it costs
nothing later. It means *this may be rewritten without notice and nothing should
depend on it* — which is true, and saying so is worth more than a claim you have
not earned.

Look at what one command wrote:
""")

nb.code("""
tree(data_spoke)
""")

nb.code("""
print("--- .github/CODEOWNERS ---")
print((data_spoke / ".github" / "CODEOWNERS").read_text())
""")

nb.md("""
Note the second line. **The instrument owner owns `calibrations/` specifically** —
because the manifest said they own the instrument, and the layout said
calibrations live there.

That single generated line is what turns *"a calibration change is reviewed by
whoever owns the instrument, not by whoever is available"* from a sentence in a
document into a review GitHub will actually require.

`tcat-spoke check` is the CI gate. It verifies the manifest is valid, that no
skeleton placeholder survived, and that CODEOWNERS still matches the stewards.
Break it the way it actually gets broken — somebody edits CODEOWNERS by hand,
because it was quicker than editing the manifest:
""")

nb.code("""
print("check:", "PASS" if tcat_spoke(["check", str(data_spoke)]) == 0 else "FAIL")
(data_spoke / ".github" / "CODEOWNERS").write_text("*\\t@somebody-else\\n")
rc = tcat_spoke(["codeowners", "--check", str(data_spoke)])
print("after a hand edit, exit code:", rc, "-- CI would fail here")
tcat_spoke(["codeowners", str(data_spoke)])
print("regenerated from the manifest; check:", "PASS" if tcat_spoke(["check", str(data_spoke)]) == 0 else "FAIL")
""")

nb.md("""
There is one source, and the other is generated from it. That is the mechanism by
which *"the metadata and the repository permission cannot drift"* is true rather
than merely intended.

A spoke with no records is a spoke. But the point is the records, so here is one
— the smallest thing that validates — and the one place an advisory warning has a
consequence:
""")

nb.code("""
sample = {"schema_version": "0.2.0", "sample_id": "DEMO-1", "status": "ok",
          "access_status": "internal", "license": "CC-BY-4.0"}
(data_spoke / "samples" / "DEMO-1.json").write_text(json.dumps(sample, indent=2))

from tcat_data.cli import main as tcat_validate
print("validate:", "PASS" if tcat_validate(["all", str(data_spoke)]) == 0 else "FAIL")

before = validate(sample, "sample", version="0.2.0")
sample["maturity"] = {"rung": "working", "entered_at": "2026-09-09",
                      "warnings_accepted": [{"pointer": w.pointer,
                                             "reason": "accepted for this demonstration, with a reason of real length"}
                                            for w in before.warnings]}
after = validate(sample, "sample", version="0.2.0")
claim = [w for w in after.warnings if w.pointer == "/maturity/rung"]
print(f"{len(before.warnings)} warning(s); claims `working` with every one accounted for:",
      "quiet" if not claim else claim[0].message)
""")

nb.md("""
**Warnings are advice and never fail anything.** The honest thing to do with a
warning you have decided to live with is to *record* it rather than silence it —
that is `warnings_accepted`, and it is what makes a `working` claim mean
something. Had we claimed `working` without accounting for them, the validator
would have said so, by name and by count. The consequence attaches to a **claim
somebody chose to make**, never to a build.
""")

# ======================================================================
nb.md("""
---
## 2. A tool spoke

Same command, `--kind tool`. The skeleton is a complete, installable package with
an example tool that already conforms to the contract (`tcat-conform` passes on it
before you have written a line), so you start from something that works and
replace its body. `init` renames the example package after your spoke and gives
the command a suffix — the bare declared name (`tcat-fit`) belongs to the
canonical implementation the tool standard's declaration names, and a second
implementation of the same declared tool takes a suffix and registers beside it.
""")

nb.code("""
tool_answers = {**answers, "spoke_id": "example-fitter", "kind": "analysis",
                "name": "Example fitter -- a second implementation of tcat-fit"}
tool_answers.pop("granularity"); tool_answers.pop("layout")
Path("tool-answers.json").write_text(json.dumps(tool_answers))

tool_spoke = Path("example-fitter")
rc = tcat_spoke(["init", str(tool_spoke), "--kind", "tool", "--answers", "tool-answers.json"])
print("\\nexit code:", rc)
""")

nb.code("""
tree(tool_spoke, limit=24)
print()
for line in (tool_spoke / "pyproject.toml").read_text().splitlines():
    if line.startswith(("name =", "tcat-fit-")):
        print("pyproject:", line)
print("fingerprint:", json.loads((tool_spoke / ".tcat-fingerprint.json").read_text())["packages"])
""")

nb.md("""
Three things to notice. The package is `tcat_example_fitter`, the command is
`tcat-fit-example-fitter`, and `.tcat-fingerprint.json` already records the
package's source digest — the index from a digest found in an artifact's
provenance back to a commit, which CI keeps current.

What `check` leaves for you is exactly the work only you can do: the two `REPLACE`
markers in the tool body and its wrapper, where your science goes.
""")

nb.code("""
for finding in spoke.check(tool_spoke):
    print(" ", finding)
""")

nb.md("""
Then `pip install -e .` and `tcat-conform tcat-fit-example-fitter --as tcat-fit`
is the gate — black-box, against the installed command, exactly the way CI runs it.
`START-HERE.md` in the skeleton says the rest, including the honest first
question: **should you connect anything yet, or stay in `sandbox/`?**
""")

# ======================================================================
nb.md("""
---
## 3. A campaign

`tcat-campaign init` (the same as `tcat-spoke init --kind campaign`). A campaign
has no `.tcat-spoke.json`: **its manifest is its `campaign.json`**, the record of
the study, and that record is also the campaign's **lockfile** — it pins the
identity of every tool and library the study ran with.
""")

nb.code("""
from tcat_campaign import cli as tcat_campaign

campaign_answers = {"spoke_id": "example-study", "kind": "campaign",
                    "name": "Does the example fitter reproduce the published constants?",
                    "stewards": answers["stewards"]}
Path("campaign-answers.json").write_text(json.dumps(campaign_answers))

campaign = Path("example-study")
rc = tcat_campaign.main(["init", str(campaign), "--answers", "campaign-answers.json"])
print("\\nexit code:", rc)
""")

nb.code("""
tree(campaign, limit=24)
record = json.loads((campaign / "campaign.json").read_text())
print()
print("campaign_id:", record["campaign_id"])
print("title:      ", record["title"])
print("spokes:     ", json.dumps(record["spokes"], indent=2))
""")

nb.md("""
The `spokes` entries are the pins, and they are not filled yet — `init` cannot
know which tools you will install. A campaign is a git repository (`check` reads
its committed notebooks through git, and fails outright outside one rather than
reporting none), so make it one; then `tcat-campaign check` says exactly what is
missing, and nothing else:
""")

nb.code("""
subprocess.run(["git", "init", "-q"], cwd=campaign, check=True)
rc = tcat_campaign.main(["check", str(campaign)])
print("\\nexit code:", rc, "-- the record pins nothing yet")
""")

nb.md("""
Once the toolchain is installed, `tcat-campaign pin .` asks every pinned tool
`--version` and writes `<version>+<digest8>` into the record, and from then on
`check` refuses whenever the installed toolchain is not the pinned one — and
whenever a committed notebook was executed against an identity other than the
pin. That is the whole point of a lockfile: *"which code produced this study"* is
answered by the record, not by archaeology, and re-executing on other code is a
deliberate act (install, `pin`, re-run, commit the record and the notebooks
together) rather than something that happens.

The campaign's notebooks are built on the same kit this one is — the guards
you are reading through right now (a static pre-flight, a committed toolchain, a
draft on `--no-execute`, a claim register) are the ones a real exhibit gets.
""")

nb.code("""
os.chdir(home)
shutil.rmtree(scratch, ignore_errors=True)
print("cleaned up the temporary directory", scratch.name)
""")

# ======================================================================
nb.md("""
---
<a id="agentic"></a>
## 4. Doing all of this without typing any of it

**You do not need to know git, or Python, or these commands.** You need to be able
to tell whether the work is right — and that is the one thing this framework is
built to make possible without reading code. Three commands answer it, they answer
it the same way for you as for CI, and *they*, not an agent's summary, are the truth:

| | says |
|---|---|
| `tcat-spoke check .` | the manifest is valid, nothing is left as a placeholder, CODEOWNERS matches the stewards |
| `tcat-validate all .` | every record in the repository is a valid record |
| a green tick on GitHub | the same two, run by a machine that has no stake in the answer |

So the deal with a coding agent is simple: **it does the typing, you ask for the
checks.** That is not a workaround for not knowing git — it is the same deal the
people who wrote this framework work under, which is why the checks exist.
""")

nb.md("""
### Before you start

Four things, and only the third needs you specifically.

1. **A coding agent in a terminal** — Claude Code, Codex CLI, Antigravity, Cursor's
   agent, any of them. Nothing here is specific to one. Open it in a folder where
   you keep work; the agent will make a new directory inside it.
2. **Python 3.11 or newer.** If you are not sure, ask the agent: *"do I have
   Python 3.11 or newer? if not, install it."*
3. **A GitHub account, in the `TransientCatalysis` organisation** (ask the PI to add
   you), **and the `gh` command signed in as you.** Run this one yourself:

   ```
   gh auth login
   ```

   Choose *GitHub.com* → *HTTPS* → *login with a web browser*, and paste the code it
   shows you. **This is the only step an agent cannot do for you**, because it is
   your identity, not the machine's. Everything after it, it can.
4. **Optional but worth having to hand:** your ORCID, and the name and GitHub handle
   of whoever owns the instrument your data comes from.
""")

nb.md("""
### The first thing to say

Paste something like this. Fill in the square brackets; leave the rest.

> I work at a lab in the TransientCatalysis collaboration and I have never used git.
> I want to publish measurements from my instrument as a **data spoke**.
>
> Please install the three standards from GitHub, then run
> `tcat-spoke init --kind data` to create one in a new folder called `[my-lab-data]`.
>
> My details: **[Ada Lovelace]**, **[Example University]**, GitHub **[@alovelace]**,
> ORCID **[0000-0002-1825-0097]**. I am the data steward. **[Rob]** (**[@robh]**)
> owns the instrument. Set maturity to `sandbox`.
>
> Show me each command you run and its output, and explain in one sentence what each
> one did. Do not summarise instead of showing.

That is the whole of it. `tcat-spoke init --kind data` writes the skeleton, the
manifest, the CITATION file and a `CODEOWNERS` that turns *"[Rob] reviews calibration
changes"* into a rule GitHub enforces — and the agent can answer its questions from
what you just told it.

**For a tool spoke** say `--kind tool` instead, and describe the method you want to
publish. **For a campaign** say `tcat-campaign init`, and name the data and the tools
it will combine.
""")

nb.md("""
### Four things worth saying to any agent

These are not politeness. Each one is a failure this project has actually had.

1. **"Show me the command and its output."** Every guarantee here is something a
   command prints. A paraphrase is not checkable, and an agent that has quietly
   skipped a step will summarise it as done.
2. **"Run the check."** If you see *"that should work"* or *"this is probably fine"*,
   that is the sentence to distrust — reply *"run `tcat-spoke check .` and paste what
   it says."* A check that was not run is worse than a check that failed, because a
   failure at least tells you where you are.
3. **"Leave `raw/` alone."** Raw instrument files are the record. Converting,
   renaming or "tidying" them destroys the thing everything else is derived from;
   conversion happens at ingest, into a new file, with a checksum.
4. **"Say `sandbox`."** For maturity, when you are starting. It means *this may be
   rewritten and nothing should depend on it yet* — which is true, costs nothing
   later, and is worth more than a claim you have not earned.
""")

nb.md("""
### A conversation that gets you to a published spoke

Six exchanges. Nothing in the left column is code.

| You say | What should come back | You know it worked when |
|---|---|---|
| *"Install the three standards and tell me which versions you got."* | three `pip install` lines from GitHub | it reports a version for each, and `tcat-spoke --help` runs |
| *"Make me a data spoke called `my-lab-data`, here are my details…"* | `tcat-spoke init --kind data my-lab-data` | it lists the files it created, including `.tcat-spoke.json` and `.github/CODEOWNERS` |
| *"Explain what it made, one line per file."* | prose, no commands | you can say what each folder is for |
| *"Here is a CSV from the instrument — add it as a dataset."* (drag the file in) | a new document under `manifests/`, with a checksum it computed | `tcat-validate all .` prints PASS |
| *"Check everything."* | `tcat-spoke check .` and `tcat-validate all .` | both pass, and it shows you the output |
| *"Put it on GitHub in the TransientCatalysis org, private."* | `gh repo create … --private --source . --push` | it hands you a URL that opens |

Then: **"is CI green?"** The agent can read the run — `gh run view --log-failed` —
and, more usefully, explain what a red one means. A red build is not a
disaster and usually is not your fault; it is the system telling you something
specific, and *"paste the error and explain it to me in plain language"* is a
reasonable next message.
""")

nb.md("""
### What the agent cannot do for you

Worth knowing up front, because these are the points where a confident-sounding
answer should not be taken at face value:

- **Authenticate as you.** `gh auth login` is yours (see prerequisites).
- **Decide who the stewards are.** That block becomes a GitHub permission; a typo is
  a real wrong permission, and only you know who actually owns the instrument.
- **Make a maturity claim.** `reviewed` means *a named human is answerable for this*.
  An agent cannot be answerable, so it cannot make that claim on your behalf — and
  the validator will refuse a `reviewed` record that names nobody resolvable.
- **Know whether your numbers are right.** It can tell you the pipeline ran; it
  cannot tell you the instrument was working.

### Say that an agent did it

The framework has a field for this and it is not a confession. `autonomy_level`
(`A0`–`A5`, from the TRACE-AI checklist) records **how the work was produced**;
`maturity` records **how much weight anyone should put on it**. They are independent
on purpose — part 2 laboured this point — so *"an agent produced it"* and *"a human
is answerable for it"* are two different statements, and a record can honestly carry
both. Ask the agent to set `autonomy_level` truthfully. Agent-generated work is
welcome here; agent-generated work that looks hand-checked is not.

### When you get stuck

Open an issue on the repository, and paste what you saw. **A confusing error message
is a bug in the tooling, not a gap in your knowledge** — and it is the single most
useful thing you can report, because everyone who wrote this has been reading it for
months and can no longer see what is missing from it.
""")

nb.md("""
---
## What you just saw

| | |
|---|---|
| **One command makes a repository of any kind** | the skeleton ships with the standard that defines the kind, so it cannot drift |
| **`stewards` becomes a permission** | and the instrument owner owns the calibrations directory |
| **CODEOWNERS is generated** | so it cannot drift from who actually owns the repository |
| **A tool spoke starts conforming** | you replace the body; the contract is already met |
| **A campaign's record is its lockfile** | `pin` writes the identities, `check` enforces them |
| **Warnings never fail** | but a maturity claim has to account for them |

## Now make your own

**By chat:** open a coding agent and paste the message from
[section 4](#agentic). That route is complete — it ends at a repository on GitHub
with green CI, and you will not type a line of code.

**By hand**, if you prefer:

```bash
pip install "git+https://github.com/TransientCatalysis/tcat-data-standard.git"
pip install "git+https://github.com/TransientCatalysis/tcat-tool-standard.git"
pip install "git+https://github.com/TransientCatalysis/tcat-campaign-standard.git"

tcat-spoke init --kind data     my-lab-data       # measurements
tcat-spoke init --kind tool     tcat-mymethod     # one CLI implementing a declared tool
tcat-campaign init              my-study          # data x tools -> science
```

Then create an empty repository in the `TransientCatalysis` org, push, and CI
runs the same checks you just watched. Its `START-HERE.md` takes it from there.

**When you get stuck, open an issue.** A confusing error message is a bug in the
tooling, not a gap in your knowledge — and it is the single most useful thing you
can report, because everyone who wrote this has been reading it for months and
can no longer see what is missing from it.

## Next

**[Part 4](tutorial_04_the_real_thing.md)** — the real tools in a whole campaign,
the worked example `tcat-campaign-synth-coox`, and what changes when the data is
measured.

---

*Generated by `examples/build_tutorial_03.py` in `tcat-campaign-standard`. Edit that, not this notebook.*
""")

if __name__ == "__main__":
    nb.main()
