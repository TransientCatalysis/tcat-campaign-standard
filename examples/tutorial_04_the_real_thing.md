# How this works, part 4: the real thing

**Before this:** [part 1](tutorial_01_the_pipeline.ipynb) (what the pipeline
does), [part 2](tutorial_02_the_shape.ipynb) (why it is shaped that way),
[part 3](tutorial_03_make_a_spoke.ipynb) (make one of each kind).

---

## Why this part is not a notebook

Parts 1–3 run toy tools: `worked_example.py` has the right contract and bodies
that mean nothing. This part is about the real ones (`tcat-spec`, `tcat-ingest`,
`tcat-fit`, `tcat-reduce`, `tcat-design`) doing real numerical work, and the
notebooks that show it **already exist, executed, with their outputs
committed.** Another notebook re-running them here would be a slower copy.

So this is a reading guide to a complete **campaign**:
[`tcat-campaign-synth-coox`](https://github.com/TransientCatalysis/tcat-campaign-synth-coox).
It is public, it needs nobody's permission and nobody's data, and its README is
one install block and two commands if you would rather run it than read it. The
first notebook takes a few minutes; the second reuses the first one's fit.

"The real thing" here means the real tools and a real campaign record. The
**data is synthetic, on purpose**, and the next section is why that makes it the
better first example.

---

## Why the first campaign you read is on synthetic data

The data spoke is
[`tcat-data-synth-coox`](https://github.com/TransientCatalysis/tcat-data-synth-coox):
six PRBS CO-oxidation runs at three temperatures, simulated from a three-step
microkinetic model whose constants are recorded beside the traces in
`truth/truth.json`. Every byte is written by one script, and `--check` on that
script fails if a committed file would change.

That buys the one thing no measured dataset can: **the campaign can compare what
the tools report with what is actually true.** A fit to measured data can be
good, certified and converged, and you still cannot say whether its constants
are right. Here you can, and the notebooks do.

It also keeps the example honest. The data spoke's README says, before anyone
fits anything, what this experiment can determine: CO adsorption stays at
equilibrium and adsorbed oxygen never accumulates, so the traces fix **two
combinations** of the six rate constants and little else. The example was chosen
to show the tools saying so. A demonstration in which every constant comes back
tight would teach the wrong lesson about transient data.

---

## Start with `campaign.json`

A campaign is a record before it is a set of notebooks. `campaign.json` names
the data spoke the study reads, and **pins the identity of every tool and
library it ran with** (`tcat-kinetics`, `tcat-spec`, `tcat-ingest`, `tcat-fit`,
`tcat-reduce`, `tcat-design`), each as a contract version plus a digest of the
source. That is part 1's "identity derives from the source" turned into a
lockfile: `tcat-campaign check .` refuses when the installed toolchain is not
the pinned one, or when a committed notebook was executed against something
else.

Three more files finish the picture, and each is small enough to read whole:

| File | What it is |
|---|---|
| `specs/model-spec-co-ox-3step-lh.json` | The hypothesis: three steps, six constants, a reasoned bound on each. A mechanism is an artifact, never code. |
| `src/tcat_campaign_synth_coox/session.py` | The recipe: one method per tool call, each returning the id the tool printed. It implements no tool; `check` refuses a campaign that does. |
| `toolchain.txt` | The same tools as pip lines, which is how CI installs them. The one third-party line is pinned to a commit. |

Read `session.py` with part 1 open beside it. `spec`, `ingest`, `fit`, `reduce`
and `design` are each one `subprocess` call to an installed command, and that is
all a campaign's code ever is.

---

## The two notebooks

Both are built from `examples/build_*.py`. Edit the builder, never the notebook:
the same rule, and the same kit, as the tutorials you have just read.

| | notebook | the question it answers |
|---|---|---|
| 1 | [`01_fit.ipynb`](https://github.com/TransientCatalysis/tcat-campaign-synth-coox/blob/main/examples/01_fit.ipynb) | Can the tools recover a known model? |
| 2 | [`02_design_and_reduce.ipynb`](https://github.com/TransientCatalysis/tcat-campaign-synth-coox/blob/main/examples/02_design_and_reduce.ipynb) | What do you do with a fit the data cannot fully determine? |

### Notebook 1: spec → ingest → fit

Three tools, each a command that prints one artifact id.

- **`tcat-spec`** validates the mechanism and gives it an id that covers
  everything except its prose.
- **`tcat-ingest --converter csv`** verifies each trace against the checksum in
  its manifest and copies it into the store. Run it twice and the second call
  is a cache hit, which is part 1's first claim on real files.
- **`tcat-fit`** fits every run at its own temperature, on the gradientless
  (differential) reactor. The first run is the anchor: it also determines the
  scale between rate per site and outlet fraction, which the other runs hold.

Then comes the table this campaign exists for, fitted against true, and three
things to read off it:

1. **The fit is good.** R² sits at the level the added noise allows.
2. **Two combinations are recovered.** The CO adsorption equilibrium constant
   `K1 = k1/k_1`, and the product of the O2 adsorption constant with the site
   scale, both come back within a few hundredths of a decade of the values the
   data was simulated from.
3. **Almost no individual constant is identifiable, and the tool says so.** It
   calls at most two of six identifiable in any run. The standard errors on the
   rest are enormous or infinite, and that is the tool declining to quote a
   number, not a failure.

Point 3 is the one to carry out of the notebook. A fitter that reported six
tight constants here would be wrong, and on measured data nothing would tell
you.

### Notebook 2: reduce, then design

It opens by calling the same `fit` with the same inputs and gets a **cache hit**.
Neither notebook hard-codes an id from the other; each re-derives its inputs
through the same tool calls. The content-addressed store was built so an id
would mean one computation, and it turns out to be the right seam between
documents as well.

- **`tcat-reduce`** (method `limit-ladder`) takes the fitted mechanism to its
  physical limits one at a time: a step becomes quasi-equilibrated, or a species
  scarce enough to treat as quasi-steady. It scores every move by how much the
  fit resists it, refits the candidates, and accepts a limit only if the
  residual stays inside a statistical threshold. On this data the move the fit
  resists least is equilibrating CO adsorption, and the move it accepts is
  treating adsorbed oxygen as quasi-steady. Both are true of the model the data
  came from.
- **`tcat-design`** ranks candidate PRBS experiments by how much they would
  tighten what the fit left open. Before ranking anything it sets aside the
  directions no local design can help: two constants that are one degree of
  freedom under two names, and constants the fit carried no information about.

---

## Read the caveats too — they are the point

The notebooks state their own limits in their own prose. Three are worth
following carefully, because each is a habit you will need on your own data.

**A refit that fails is recorded, not hidden.** The equilibrated-adsorption
candidate is the physically expected reduction, and its refit can fail to start:
from a clean surface, the equilibrated form of this bistable model can settle on
the oxygen-covered branch. The ladder writes `refit-failed` beside the candidate
and moves on. The notebook shows the table as it came out and says why.

**A design ranking is a direction, not a prescription.** The candidate grid in
notebook 2 is the tool's built-in prototype table. Its temperatures run well
above this data's, and this model's conversion there would be far outside the
differential regime the fit assumes. A real study supplies its own rig table.
What transfers is the first block of the report: from the fit alone, the tool
identified which constants are one degree of freedom.

**The differential reactor is an assumption with a limit.** The catalyst is
taken to see the feed composition. The data generator refuses any run above 10%
conversion for exactly that reason, and a study on a real bed has to make the
same check on its own data before trusting a constant from this reactor model.

And the habit under all three: **every number the prose states is a registered
claim.** `S.claim("worst R2 over the six runs", worst_r2, 0.98, 1.0)` records the
number and the band the sentence above it depends on, and the last cell,
`S.check_claims()`, fails the notebook if a re-execution moves a number out of
its band. Prose cannot drift from its numbers without the build saying so. That
is part 1's argument about staleness, applied to the document you are reading.

Both notebooks carry **Maturity: sandbox** in their first cell. A committed,
executed notebook is not automatically a reviewed one, and the framework's own
language is only worth something if its examples use it honestly.

---

## What changes when the data is measured

Everything above stays true. What arrives on top is that **measured data is not
clean, and the framework's job is to make that visible.** Three things real
instrument exports turn up, each of which the data standard can express:

**The instrument does not record what you think it records.** For a mass
spectrometer the canonical layer is **raw ion counts**, not the mole fractions
the vendor workbook exports. The sensor model between them is a separate,
versioned calibration artifact applied by a `tcat-calibrate` tool, and it is
verified by re-deriving the workbook's own numbers to the bit. A tolerance would
leave room for a wrong cracking fraction to hide; bit-identity does not.

**A recorded number may be a bound and not a measurement.** A channel clamped at
zero upstream is, once written to a CSV, indistinguishable from a real
observation, and a least-squares fit treats every clamped point as exact.
Channels carry a `censoring` block so the record can say so, and whether a clamp
is applied is a hashed parameter.

**A workbook can declare one number and apply another.** When a parameter cell
and the formulas disagree, the chain is read from the **formulas**, and the
declared value is preserved under `declared_unused` for the instrument's owner
to rule on. It is never silently transcribed.

None of these shows up in synthetic data. That is the limit of this example.

---

## What to take from it

| | |
|---|---|
| **A campaign is a record first** | `campaign.json` pins what ran; `check` holds the notebooks to it |
| **A campaign implements nothing** | its code is one method per tool call |
| **A good fit is not a set of identifiable constants** | and the fit report is where the difference is stated |
| **A refusal is a result** | `refit-failed`, an infinite standard error and a pinned direction are the tools doing their job |
| **Every number in the prose is a claim** | so a re-execution that moves one fails loudly |

## Where to go from here

- **Want to run it?** The campaign's README: one install block, then
  `python examples/build_01_fit.py` and `build_02_design_and_reduce.py`.
- **Your own data, your own account, any domain?**
  [`OUTSIDE-USE.md`](../OUTSIDE-USE.md): install, data spoke, tool spoke,
  campaign, CI, each part ending at a command that says whether you got it
  right.
- **Making your own spoke?** Back to [part 3](tutorial_03_make_a_spoke.ipynb), then
  the skeleton's `START-HERE.md`.
- **Hit a rule and want to know why it exists?** `STANDARD.md`, `CONTRACT.md` or
  `CAMPAIGN.md`. Every rule states the failure it prevents.

---

*Part 4 of 4. Parts 1–3 are notebooks in this directory and run on synthetic data.*
