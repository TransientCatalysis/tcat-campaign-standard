# The campaign standard

<!-- VERSION: 0.6.0 -->

**Standards version:** 0.6.0 · depends on `tcat-tool-standard` ≥ 0.7 and
`tcat-data-standard` ≥ 0.15 (schema 0.11.0). Normative; `tcat_campaign` implements it and
`tcat-campaign check` enforces what can be enforced.

## 1. What a campaign is

**Tools mint artifacts; libraries compute; campaigns combine.** A campaign is a repository
where science happens and nothing is implemented: it names the data spokes and the tool spokes
a study runs on, holds the model specifications, pipelines and notebooks that run them, and
records what came out. It defines no `Tool`. If a campaign finds itself writing a fitter, a
sensor model or a design criterion, that code is a tool spoke (`tcat-tool-standard/CONTRACT.md`)
or a library, and the campaign depends on it.

The public worked example is `tcat-campaign-synth-coox`. A new campaign starts with `tcat-campaign init <dir>` (= `tcat-spoke init --kind campaign`), which materialises the skeleton this standard ships; the four tutorials in `examples/` walk a newcomer through the whole stack.

## 2. The record is the manifest, and the lockfile

A campaign carries one `campaign.json` at its root: the `campaign` document kind of the data
standard (schema ≥ 0.3.0). It is the campaign's manifest -- id, title, status, milestone,
maturity, the artifacts that are its results -- and its **lockfile**: every `spokes` entry that
is an object pins an identity the study ran with,

```json
{ "name": "tcat-fit", "kind": "tool", "version": "0.1.0", "digest": "e0a4f9f8" }
```

`name` is the repository; for the canonical implementation of a declared tool that is also its
command, and `tcat-campaign check` asks `<name> --version` and requires `<version>+<digest8>` to
match. A pin's `name` must match `^[a-z][a-z0-9-]*$` and is run only as `shutil.which` resolves
it on `PATH`, so a record can never make `check` execute a file by path. A `library` pin is checked
against the installed package, imported as its name with `-` replaced by `_`. A library need not be
ours (schema ≥ 0.11.0): its `version` may be a canonical PEP 440 version, and a plugin that installs
as a namespace subpackage names its import,

```json
{ "name": "discopt-doe", "kind": "library", "version": "0.4.0", "digest": "1a2b3c4d", "import": "discopt.doe" }
```

Its version is the package's `__version__` literal when it has one, otherwise the installed
distribution's (the pin's `name`). Two consequences of the namespace layout, stated so nobody
mistakes them for drift: checking `discopt.doe` imports `discopt` (Python cannot locate a
subpackage without its parent), and a pin on the parent `discopt` digests its whole directory,
plugins installed into it included -- so upgrading a plugin moves the parent's digest too. A data
spoke is named as a
bare string; it has no version to pin. `tcat-campaign pin` rewrites the pins' versions and digests from the installed
toolchain, keeping everything else a pin says (its `import`, its notes) -- run it, and commit the record, in the same commit as any change to what the
campaign installs. **A record that pins some tools and not others is incomplete, and `check`
says so**; a study whose record pins nothing cannot say which code produced it.

## 3. Layout

```
campaign.json          the record (section 2)
pipeline/              the expensive runs, each writing into a store
examples/              notebook builders on the kit, and the notebooks they produce
src/<campaign>/        code only this study needs: its recipe (a Session), its objective,
                       its summaries. Never a Tool.
tests/                 the guards below, and whatever the study's own claims need
.tcat-fingerprint.json optional; if present, `check` requires it current
```

## 4. Notebooks are exhibits

A committed notebook is read as a result. The kit (`tcat_campaign.notebook.Notebook`) makes
the rules structural rather than remembered:

* **Edit the builder, never the `.ipynb`.** The notebook is generated; a builder is the recipe.
* **`--no-execute` writes `<stem>.draft.ipynb`, never the committed path.** An un-executed
  document written over an exhibit is indistinguishable from a killed build, and
  `git add -A` then commits an empty notebook over a good one (it happened).
* **Execution stages through a temporary file** and writes the target once, at the end, so the
  tracked exhibit is never modified mid-run and every artifact records a recoverable sha.
* **The toolchain must be committed.** Before executing, the kit refuses if any installed
  `tcat_*` package -- the campaign's own, the tools, the libraries, the standards -- has
  uncommitted changes under its package directory, or a stale fingerprint index. Scoped to
  packages: a sibling builder writing its own tracked notebook refuses nothing.
* **The toolchain must not move mid-run.** The kit fingerprints every installed package's
  normalised source at the start and refuses to write the exhibit if the fingerprint changed
  (measured: a concurrent commit forked one notebook's chain 30 artifacts to 1).
* **A static pre-flight** refuses a cell that uses a name nothing before it defines, and a
  document that lost a block (census floors per notebook, and shape rules). A floor sits AT
  the document's current size; a campaign's tests assert that.
* **Every number the prose asserts is a claim.** `ClaimRegister.claim(what, value, lo, hi)`;
  the last cell calls `check_claims()` and the notebook FAILS on drift. Bands come from the
  executed value, prose is written to match, a caveat whose defect is fixed is deleted. A
  literal exact band is a real claim; a band computed from its own value is vacuous, and a
  campaign's tests scan its builders for that shape.
* **A failed execution writes `<stem>.failed.ipynb`** beside the target and re-raises, so a
  half-hour run's outputs are inspectable.

## 5. Maturity

The record's `maturity` (data standard, STANDARD.md 15) says how much weight someone else may
put on the study: `sandbox`, `working`, `reviewed`, `published`. A notebook whose numbers nobody
has signed for is `working` and says so in its front matter; `reviewed` is where a named
steward becomes answerable. Retiring a notebook removes it from the tree, not from history,
and the campaign's README names the commit it is recoverable from.

## 6. A campaign must be renderable

A study that cannot be drawn from its own records is a study nobody can review. `tcat-diagram`
(in the tool standard, because it also draws single artifacts and the declared pipeline) renders
a campaign from the same records that prove it:

```bash
tcat-diagram --campaign campaign.json --store <store> -o study.drawio   # the study, from provenance
tcat-diagram --check study.drawio --store <store>                       # does the picture still match?
tcat-diagram --replay study.drawio --execute --store <store>            # does it still reconstruct?
```

Every block carries the full record as machine-readable attributes, each member is badged with the
role the record gives it, and the record's pinned identities are drawn beside the lineage -- so the
diagram also reports any artifact produced by code the record does not pin. **A rendered diagram is
not committed**, deliberately: `--check` needs a store, CI has none, and a committed picture nobody
can check is exactly the drawn-by-hand artifact this replaces. Generate it when a human needs it.

The division of labour with section 7: `tcat-campaign check` asks whether the study's own record is
true; `tcat-diagram` shows what the record describes. They read the same fields, which is why they
can disagree -- and on 2026-09-09 they did, which is how a record pointing at superseded artifacts
was found.

## 7. `tcat-campaign check`

Fails, by item, when: `campaign.json` is missing or invalid; it pins nothing; a pin's name is not
a command name; a pin is not the installed identity (or is pinned without a digest); a file under
`src/` defines a `Tool`; git cannot list the committed notebooks (outside a repository, `check`
fails rather than reporting none); a committed notebook has un-run code cells, error outputs, an `@dirty` identity, no `git_sha` in
its outputs, or a `git_sha` of `dirty`/`unknown`; a committed notebook records a pinned tool at an
identity other than the pin (it was executed against code the lockfile does not name), unless
the notebook is HELD and ran on exactly its held identities; a hold names a notebook that is not
committed; a FROZEN campaign's environment lock is missing; the fingerprint index is stale. With
`--store` (or `$TCAT_STORE`) it also walks every artifact the record names and their lineage, and
fails on one recorded at an identity other than the pin, one missing from the store, and one that is
**not auditable**: produced by a tool the campaign does not pin, or recorded with no
`source_digest`. Seeds are reported, not audited. Without a store that half is skipped and the
summary says so. Run
it in CI after installing the pinned toolchain -- or, for a frozen campaign, its environment lock.

## 8. Freezing and holding

A campaign that tracks `main` is re-executed whenever a tool it pins moves. That is the right rule
while a study is being developed and the wrong one after it: a published study should stay what it
was, a dormant one should cost nothing, and an expensive notebook should not be re-run because a
refactor moved a digest. Two recorded decisions relax it (schema 0.7.0, PI 2026-10-05). Neither
weakens what `check` guarantees: every exhibit ran on exactly the code the record names.

**Freeze** (`tcat-campaign freeze --reason "..."`). The whole campaign is checked against its own
pins, never `main`. Freezing requires a campaign that passes `check` and holds nothing (with
`--store`, or `$TCAT_STORE`, the artifact audit runs too; without a store freeze says loudly that
the record's artifacts were not audited), sets
`status` to `complete` (or `abandoned`), and writes `frozen-environment.txt`: the commit of every
TransientCatalysis package and the version of every third-party one, so the code can be installed
again after `main` has moved on. Commit both together. From then on:

- CI installs the lock instead of `main` (third-party lines first, in a step with no credential;
  ours with `--no-deps`, in the step that holds the org token) and runs `check` as usual.
- The repin bot does not re-pin it. Monthly it reports **drift** -- which pinned code has since
  changed on `main` -- in one issue labelled `drift`. Informational; nothing fails.
- A pull request may change prose, licensing and CI (`*.md`, `docs/`, `LICENSE`, `CITATION.cff`,
  `.github/`) and how the record describes itself (`title`, `description`, `notes`, `milestone`,
  `maturity`). Anything else is the study's science, and `tcat-campaign frozen-diff` refuses it.
  A `--base` that does not resolve (a shallow checkout) fails rather than passing unread.

**Unfreeze** (`tcat-campaign unfreeze --reason "..."`) in the same pull request as the change that
needs it. Status returns to `active`, the lock is deleted, and the note records both decisions; then
`tcat-campaign pin` and re-execute what `check` lists. Nothing unfreezes automatically: a routine
commit must not turn a finished study back into a moving one. A **published** campaign is not
unfrozen in place unless `--in-place` is given: start a new campaign that reuses its artifacts, and
mark this one `superseded` when the new one is published.

**Hold** (`tcat-campaign hold <notebook> --reason "..."`). One committed notebook, in a campaign that
still tracks `main`, is checked against the identities it last ran on instead of the pins. It must
still have run on exactly those, and `check` reports it as held rather than passing it silently.
Artifacts recorded at a held identity are accepted by `check --store`. `tcat-campaign release
<notebook>` puts it back under the pins, which usually means re-executing it. A frozen campaign
holds nothing: it has one toolchain, and a hold would be a second.

## 9. Versioning

This document's version is the package version. It moves when a rule here changes; the kit's
behaviour is covered by the package's own tests. The dependency direction has no exceptions:
campaign standard → tool standard → data standard, never back.
