# Using the framework outside the collaboration

For anyone who wants the machinery for their own science, in their own GitHub account, in
any domain. The standards, the libraries and the tools are public; nobody has to grant you
access. Electrochemistry is the running example; crystallization, bioelectrochemistry or
anything with a measured response to a programmed input works the same way.

**Want to see it run first?** [`tcat-campaign-synth-coox`](https://github.com/TransientCatalysis/tcat-campaign-synth-coox)
is the worked example: a complete campaign on synthetic data, with executed notebooks that
fit, reduce and design against a known model. Its README is one install block and two
commands. [`examples/tutorial_04_the_real_thing.md`](examples/tutorial_04_the_real_thing.md)
is a reading guide to it. Come back here when you want the same thing on your own data.

**What you get:**
- content-addressed results: the same computation always has the same id, on any machine;
- a provenance record behind every result;
- datasets validated against a standard;
- tools checked against a contract;
- a campaign whose notebooks are held to the exact code they ran on.

**This is one-way.** You use the toolchain and the org gets nothing from you, with one
exception:
- No pull requests to the standards.

**The exception is issues.** When the infrastructure gets in your way (a rule that assumes
catalysis, an error that does not name the field, a doc that is wrong), open an issue on the
repository it belongs to. That is how it hardens.

Nothing you mint leaves your machine unless you push your own repositories.

The whole path, in five parts: install, data, tool, campaign, CI. Each part ends at a command that
tells you whether you got it right.

---

## 1. Install

Python 3.11. Nothing here is on PyPI, and the repositories are public, so every line is a
plain `pip install` from GitHub: no token, no login. **The order matters.** The packages
depend on each other by name, and pip can only satisfy a name that is already installed.

```bash
python3.11 -m venv .venv && source .venv/bin/activate      # or: uv venv --python 3.11
# 1. the three standards, in this order
pip install "git+https://github.com/TransientCatalysis/tcat-data-standard.git"
pip install "git+https://github.com/TransientCatalysis/tcat-tool-standard.git"
pip install "git+https://github.com/TransientCatalysis/tcat-campaign-standard.git"
# 2. to get data into a store: the kinetics library (numpy only), then the ingest tool
pip install "git+https://github.com/TransientCatalysis/tcat-kinetics.git"
pip install "git+https://github.com/TransientCatalysis/tcat-ingest.git"
export TCAT_STORE=~/tcat-stores/my-study          # where results go; yours alone
```

That is all the rest of this page needs. The kinetics tools themselves (`tcat-fit`,
`tcat-reduce`, `tcat-design`) are for surface microkinetics; if that is your science,
install them after the lines above, again in order:

```bash
# third-party, pinned to a commit: its current head needs Python 3.12, and this stack runs on 3.11
pip install "git+https://github.com/jkitchin/discopt-mkm@9e0af16189c4e1c7dfb90dc626062ddc31906e3f"
pip install "tcat-kinetics[fit] @ git+https://github.com/TransientCatalysis/tcat-kinetics.git"
pip install "git+https://github.com/TransientCatalysis/tcat-spec.git"
pip install "tcat-fit[fit] @ git+https://github.com/TransientCatalysis/tcat-fit.git"
pip install "tcat-reduce[fit] @ git+https://github.com/TransientCatalysis/tcat-reduce.git"
pip install "tcat-design[fit] @ git+https://github.com/TransientCatalysis/tcat-design.git"
```

Commands you now have:
- `tcat-spoke` and `tcat-validate` (data);
- `tcat-conform`, `tcat-provenance`, `tcat-diagram` and `tcat-tools` (tools);
- `tcat-campaign` (campaigns);
- `tcat-ingest`.

---

## 2. Your data: a data spoke

```bash
tcat-spoke init --kind data --owner <your-account> my-echem-data     # interactive
#   or non-interactively: --answers answers.json (keys: `tcat-spoke init --help`)
```

Put instrument files in `raw/` and write one `dataset` document per run in `manifests/`,
starting from `manifests/_example.json`. `START-HERE.md` in the new directory walks through the
fields. Declare `"schema_version": "0.8.0"` or later: that is the version the installed standard
names in `.standard-version`. What matters outside catalysis is the protocol: since 0.8.0, a
perturbation that no named protocol describes is a `custom` protocol.

```json
"protocol": {
  "protocol": "custom",
  "parameters": {
    "name": "echem.potential-step",
    "description": "Potential step from open circuit to -0.400 V vs Ag/AgCl, held 60 s, 0.1 M H2SO4.",
    "inputs": [
      {"quantity": "potential", "units": "V vs Ag/AgCl", "channel": "potential_V"}
    ]
  },
  "base_conditions": {"temperature_K": 298.15, "electrolyte": "0.1 M H2SO4", "pH": 1.0}
}
```

- **`inputs`** lists what you DRIVE: the quantities a model is forced with. Each needs either
  the `channel` that records the executed input, or a programmed `schedule` of segments, or
  both. Each segment ramps linearly from `from` to `to` over `duration_s`; a hold has
  `from == to`. For example, hold, cool, hold:

  ```json
  [{"duration_s": 600, "from": 333, "to": 333}, {"duration_s": 4800, "from": 333, "to": 293},
   {"duration_s": 1200, "from": 293, "to": 293}]
  ```

  A perturbation that cannot be reconstructed cannot be fitted. The validator does not
  check that a schedule spans the record, so check that yourself.
- **`base_conditions`** needs only `temperature_K`. Pressure is optional. Add your own
  operating-point fields by name.
- **`measurement_type`** is free text. An unfamiliar value such as `chronoamperometry`
  draws a warning, not an error.
- **`sample_id`** is your electrode, crystal batch or culture.
- **Units** are free text on every channel.
- **`provenance`**: a hand-written raw record has no tool run to describe, so give a bare
  id string, not an object:

  ```python
  from tcat_data.ids import make_artifact_id
  make_artifact_id(tool="raw", name="kroe-run-001", when="2026-10-08", tool_version="0",
                   inputs=[], parameters={"source": "reactor-3"})   # -> raw-kroe-run-001-2026-10-08-afbe51
  ```

  An object form must name a `tcat-` tool. Omit `calibration_ref` on raw data; `null` is
  refused.

**Check:** `tcat-validate all .` passes. Warnings never fail.

---

## 3. Into the store

```bash
tcat-ingest --manifest my-echem-data/manifests/run-001.json --converter csv     # prints one id: canon-...
```

`--converter csv` is the generic converter: it takes a CSV that is already in the layout
your `dataset` document declares, checks it against the declared channels, and copies it
into the store. The default, `ms-csv`, is for one mass-spectrometer workbook export and is
not what you want outside that instrument.

The id is the handle every tool takes with `--in`. Inside a tool, `ctx.input_path(0)` is
that artifact's directory. It holds `dataset.json` (your record: channels, protocol, schedule)
and the data files at its root, by file name. The record's `files[].path` still names where
they were in your spoke. Reading the `custom` protocol is your tool's job: no shared schedule
evaluator exists yet.

---

## 4. Your tool: a tool spoke

A tool wraps your model and fit as a command that obeys the contract (`tcat-tool-standard/CONTRACT.md`):
- it prints exactly ONE artifact id on stdout, and sends everything else to stderr (`ctx.log`);
- it writes only into `ctx.workdir`;
- **every input that changes the output enters the id.**

The SDK does the rest: argument parsing, hashing, caching, atomic commit and provenance.

```bash
tcat-spoke init --kind tool --owner <your-account> tcat-echem-fit
cd tcat-echem-fit && git init && git add -A && git commit -m skeleton
```

When it asks which hub tool you implement, leave it blank: your tool is your own. That gives
you:
- **`src/tcat_echem_fit/science.py`**: the toy model to replace with yours. It is a
  Langmuir–Hinshelwood example and means nothing in your domain.
- **`src/tcat_echem_fit/tool.py`**: the contract code. Edit `_add_arguments`,
  `_hashed_parameters` and `_run`. Read `ctx.input_path(0)`, which is the ingested
  dataset, and write your result into `ctx.workdir`. An `Ensemble` (point estimate plus
  samples) is the standard result shape.
- **`declarations/tcat-echem-fit.tool.json`**: YOUR declaration (inputs, output, parameters,
  which are hashed). It stays in your repository. Keep it in step with `tool.py`; the tests
  check that.

The tool name must start with `tcat-`. Hashed parameter values (`model=single-exponential`)
are your own names: the hub's capability registries govern only the hub's tools.

```bash
pip install -e ".[dev]"                            # editable, from the COMMITTED checkout
tcat-echem-fit --in canon-...                      # prints one id
tcat-conform tcat-echem-fit --declaration declarations/tcat-echem-fit.tool.json
tcat-spoke fingerprint . && git commit -am "fingerprint"    # after every change to src/
pytest -q && tcat-spoke check .
```

`tcat-spoke fingerprint` prints the package's own digest. `--version` and the campaign pins
show the digest combined with the libraries the tool declares, so the two numbers differ
(tcat-tool-standard#16).

**Check:** `tcat-conform` reports CONFORMS. It runs your command as a black box: determinism,
one id on stdout, a dry run that does no work, and an id that moves when a hashed parameter
does. It probes one hashed parameter and never checks your numbers. Whether EVERY
output-affecting input is hashed is still your job, and so is whether the science is right
(claims, below, catch the latter).

**Durability.** A dirty working tree mints `ephemeral` artifacts automatically. Commit,
then re-run for a durable one. A non-editable (wheel) install records `git_sha: unknown`. It
is still cached, and a later run with the same id returns that same record, so quote
results only from an editable install of a committed tree (tcat-tool-standard#18).

**The numerical methods without the CLI.** `pip install
"git+https://github.com/TransientCatalysis/tcat-fit.git@main"` (no extras: numpy only)
lets you call these on your own Jacobian. The docstrings are the reference.
- `tcat_fit.estimability`: `rank_parameters`, `magnitude_break`, `select_subset`.
- `tcat_fit.derivcheck`: `audit_jacobian`, `guarded_covariance`, `quadratic_validity`.
- `tcat_fit.threshold`: `effective_n`, `f_form_threshold`.

The `tcat-fit` command itself is for surface microkinetics and needs `[fit]` (jax).

---

## 5. Your campaign: the study

```bash
tcat-campaign init --owner <your-account> my-study
cd my-study && git init && git add -A && git commit -m skeleton
pip install -e ".[dev,notebook]"
```

1. **`campaign.json`**: under `spokes`, list your data spoke by name and each tool and library
   you run (`{"name": "tcat-echem-fit", "kind": "tool"}`, `{"name": "tcat-ingest", "kind": "tool"}`,
   `{"name": "tcat-kinetics", "kind": "library"}`).
2. **`toolchain.txt`**: the same tools as pip lines, which is how CI installs them, e.g.
   `git+https://github.com/<your-account>/tcat-echem-fit.git@main`.
3. **`tcat-campaign pin .`**: records the installed identity of each, which makes the record your
   lockfile. Then `tcat-spoke fingerprint .` and commit: the notebook builder refuses to run
   while the campaign's own package is uncommitted or its fingerprint is stale.
4. **The recipe**, in `src/<package>/session.py`: one method per step, each returning the id
   a tool printed.

   ```python
   def ingest(self, manifest): return self.run("tcat-ingest", "--manifest", manifest)
   def fit(self, canon_id, **kw): return self.run("tcat-echem-fit", "--in", canon_id, *params(**kw))
   ```
5. **A notebook**, written as `examples/build_01_<name>.py` (edit the builder, never the
   `.ipynb`). The building blocks are:
   - `S = Session()`;
   - `S.provenance(fit_id)` on every result from YOUR tools that you quote. It prints the
     `git_sha` that `check` requires. Do not call it on an org tool installed from `git+`
     (`tcat-ingest` above): a wheel records `git_sha: unknown`, and `check` refuses that.
     Install an org tool editable from a clean clone (`git clone`, then `pip install -e`)
     if you need to quote its sha;
   - `S.claim("fitted tau, s", tau, lo, hi)` for every number the prose states;
   - `S.check_claims()` last.

   Read a result back with:
   ```python
   from tcat_tool.sdk.store.local import LocalStore
   from tcat_tool.sdk.ensemble import Ensemble
   ens = Ensemble.read(LocalStore(S.store).get(fit_id))
   ```
   Then run `python examples/build_01_<name>.py`. It refuses to execute while any installed
   tool has uncommitted code. It also refuses a document that is mostly code: each markdown
   cell needs at least 20 characters of prose, and the census floors are set at the top of
   the builder.
6. **`artifacts`** in `campaign.json` must name at least the headline result, e.g.
   `{"ref": "<fit id>", "kind": "ensemble", "role": "the fitted rate constant"}`. The kinds
   are `dataset`, `ensemble`, `model`, `calibration`, `protocol`, `sample`, `artifact` and
   `external` (tcat-data-standard#12).
7. Commit the executed notebook and the record.

**Check:** `tcat-campaign check .` passes. That means:
- the record is valid;
- the pins match what is installed;
- no tool is implemented in the campaign;
- every notebook executed clean on exactly the pinned code.

To see where a result came from: `tcat-provenance --in <id>` shows its record, and
`tcat-diagram --campaign campaign.json --store $TCAT_STORE -o study.drawio` draws the study.

---

## 6. CI in your own account

The skeletons' workflows install the toolchain from the org's public repositories, so CI
in your account needs **no secret and no token** for them.

| Repository | What CI runs |
|---|---|
| Data spoke | `tcat-validate` |
| Tool spoke | `tcat-conform --declaration` and checks the declaration |
| Campaign | installs `toolchain.txt`, then runs `tcat-campaign check` |

**The one case that needs a secret: a private repository of your own.** If your campaign's
`toolchain.txt` names a tool you keep private in your account, CI cannot read it without a
credential. Add one repository secret to the campaign:

```bash
gh secret set TCAT_HUB_TOKEN --repo <your-account>/<campaign>   # a token that can read YOUR private repositories
```

`tcat-campaign init --owner <your-account>` writes your account into the campaign
workflow's credential lines, so the token is attached to URLs in the org and in your
account and to nothing else. If everything you depend on is public, leave the secret
unset: the workflow runs the same steps with an empty token, and a public repository does
not ask for one.

**Which lines of `toolchain.txt` are installed where.** Lines in the org or in your own
account install in the step that may hold the token. Every other line (a solver on someone
else's GitHub, say) installs first, in a step that holds no token, because installing a
package runs its build code. Pin those to a commit, as the `discopt-mkm` line in section 1
is pinned.

If the campaign later moves into the org, delete your account's two `GIT_CONFIG_*_1` lines
from `.github/workflows/campaign.yml` (and set `GIT_CONFIG_COUNT` back to 1): the org's
security check refuses a token beside any account but the org.

---

## Connecting later

None of this has to change if your work ever joins the collaboration. Identities are digests
over the code you ran, so a study on the org's tools mints the same ids wherever it lives.
Connecting would mean:
- transferring the repositories (GitHub keeps history), and for a campaign, removing your
  account's credential lines from its workflow (section 6);
- proposing your tool's declaration to the hub;
- naming a recurring `custom` protocol.

That is a conversation for then, not a cost now.

## Known rough edges (open issues)

- tcat-tool-standard#16: the fingerprint index cannot yet trace a provenance digest to a commit.
- tcat-tool-standard#17: `host` is recorded in provenance.
- tcat-tool-standard#18: wheel installs mint durable artifacts with `unknown` sha.
- tcat-data-standard#11: some validation errors do not name the field (`provenance.artifact_id`).
- tcat-data-standard#12: artifact kind vocabulary.
- tcat-data-standard#13: catalysis-flavoured field descriptions.
- tcat-fit#15: the CLI needs jax.

Add to them.
