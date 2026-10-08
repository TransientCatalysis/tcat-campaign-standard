# Using the framework outside the collaboration

For someone with read access to the TransientCatalysis repositories who wants the
machinery for their own science, in their own GitHub account, in any domain. Electrochemistry
is the running example; crystallization, bioelectrochemistry or anything with a measured
response to a programmed input works the same way.

**What you get:**
- content-addressed results: the same computation always has the same id, on any machine;
- a provenance record behind every result;
- datasets validated against a standard;
- tools checked against a contract;
- a campaign whose notebooks are held to the exact code they ran on.

**This is one-way.** You use the toolchain and the org gets nothing from you, with one
exception:
- No pull requests to the standards.
- No uploads to the project's data platform (Dataerai).
- No registration in `tcat-index`.

**The exception is issues.** When the infrastructure gets in your way (a rule that assumes
catalysis, an error that does not name the field, a doc that is wrong), open an issue on the
repository it belongs to. That is how it hardens.

Nothing you mint leaves your machine unless you push your own repositories.

The whole path, in five parts: install, data, tool, campaign, CI. Each part ends at a command that
tells you whether you got it right.

---

## 1. Install

Python 3.11. The repositories are private, so `git` needs credentials for github.com: a
`gh auth login`, or a classic personal access token with `repo` scope.

```bash
python3.11 -m venv .venv && source .venv/bin/activate      # or: uv venv --python 3.11
pip install "git+https://github.com/TransientCatalysis/tcat-data-standard.git@main"
pip install "git+https://github.com/TransientCatalysis/tcat-tool-standard.git@main"
pip install "git+https://github.com/TransientCatalysis/tcat-campaign-standard.git@main"
# to get data into a store (it brings tcat-kinetics, numpy only):
pip install "git+https://github.com/TransientCatalysis/tcat-kinetics.git@main" \
            "git+https://github.com/TransientCatalysis/tcat-ingest.git@main"
export TCAT_STORE=~/tcat-stores/my-study          # where results go; yours alone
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

Put instrument files in `raw/` and write one `dataset` document per run in `manifests/`.
`START-HERE.md` in the new directory walks through the fields. What matters outside catalysis
is the protocol: since schema 0.8.0, a perturbation that no named protocol describes is a
`custom` protocol.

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
  the `channel` that records the executed input, or a programmed `schedule` of hold/ramp
  segments (`[{"duration_s": 4800, "from": 333, "to": 293}]` for a linear cooling). A
  perturbation that cannot be reconstructed cannot be fitted.
- **`base_conditions`** needs only `temperature_K`. Pressure is optional. Add your own
  operating-point fields by name.
- **`measurement_type`** is free text. An unfamiliar value such as `chronoamperometry`
  draws a warning, not an error.
- **`sample_id`** is your electrode, crystal batch or culture.
- **Units** are free text on every channel.
- **`provenance.artifact_id`** must look like `<prefix>-<name>-YYYY-MM-DD-<6 hex>`. Generate
  it with `tcat_data.ids.make_artifact_id`.

**Check:** `tcat-validate all .` passes. Warnings never fail.

---

## 3. Into the store

```bash
tcat-ingest --manifest my-echem-data/manifests/run-001.json     # prints one id: canon-...
```

The id is the handle every tool takes with `--in`. Known rough edge (tcat-ingest#9): there is
no generic CSV converter yet. A non-MS CSV is copied unchanged but labelled `ms-csv`.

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
pip install -e .                                   # editable, from the COMMITTED checkout
tcat-echem-fit --in canon-...                      # prints one id
tcat-conform tcat-echem-fit --declaration declarations/tcat-echem-fit.tool.json
tcat-spoke fingerprint . && pytest -q && tcat-spoke check .
```

**Check:** `tcat-conform` reports CONFORMS. It runs your command as a black box: determinism,
one id on stdout, a dry run that does no work, and an id that moves when a hashed parameter
does.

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
   lockfile.
4. **The recipe**, in `src/<package>/session.py`: one method per step, each returning the id
   a tool printed.

   ```python
   def ingest(self, manifest): return self.run("tcat-ingest", "--manifest", manifest)
   def fit(self, canon_id, **kw): return self.run("tcat-echem-fit", "--in", canon_id, *params(**kw))
   ```
5. **A notebook**, written as `examples/build_01_<name>.py` (edit the builder, never the
   `.ipynb`). The building blocks are:
   - `S = Session()`;
   - `S.provenance(fit_id)` on every result you quote, which prints the `git_sha` that
     `check` requires;
   - `S.claim("fitted tau, s", tau, lo, hi)` for every number the prose states;
   - `S.check_claims()` last.

   Read a result back with:
   ```python
   from tcat_tool.sdk.store.local import LocalStore
   from tcat_tool.sdk.ensemble import Ensemble
   ens = Ensemble.read(LocalStore(S.store).get(fit_id))
   ```
   Then run `python examples/build_01_<name>.py`. It refuses to execute while any installed
   tool has uncommitted code.
6. Commit the executed notebook.

**Check:** `tcat-campaign check .` passes. That means:
- the record is valid;
- the pins match what is installed;
- no tool is implemented in the campaign;
- every notebook executed clean on exactly the pinned code.

To see where a result came from: `tcat-provenance --in <id>` shows its record, and
`tcat-diagram --campaign campaign.json --store $TCAT_STORE -o study.drawio` draws the study.

---

## 6. CI in your own account

The skeletons' workflows install the toolchain from the org, which is private. Your account
gets no org secrets, so add one repository secret to each repository:

```bash
gh secret set TCAT_HUB_TOKEN --repo <your-account>/<repo>   # a classic PAT, `repo` scope, from an account that can read the org
```

| Repository | What CI runs |
|---|---|
| Data spoke | `tcat-validate` |
| Tool spoke | `tcat-conform --declaration` and checks the declaration |
| Campaign | installs `toolchain.txt`, then runs `tcat-campaign check` |

---

## Connecting later

None of this has to change if your work ever joins the collaboration. Identities are digests
over the code you ran, so a study on the org's tools mints the same ids wherever it lives.
Connecting would mean:
- transferring the repositories (GitHub keeps history);
- proposing your tool's declaration to the hub;
- naming a recurring `custom` protocol.

That is a conversation for then, not a cost now.

## Known rough edges (open issues)

- tcat-ingest#9: no generic CSV converter.
- tcat-tool-standard#16: the fingerprint index cannot yet trace a provenance digest to a commit.
- tcat-tool-standard#17: `host` is recorded in provenance.
- tcat-tool-standard#18: wheel installs mint durable artifacts with `unknown` sha.
- tcat-data-standard#11: some validation errors do not name the field (`provenance.artifact_id`).
- tcat-data-standard#12: artifact kind vocabulary.
- tcat-data-standard#13: catalysis-flavoured field descriptions.
- tcat-fit#15: the CLI needs jax.

Add to them.
