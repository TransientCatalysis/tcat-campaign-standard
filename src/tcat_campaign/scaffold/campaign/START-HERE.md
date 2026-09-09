# Start here

A **campaign** is where science happens and where nothing is implemented: it combines data
spokes and tool spokes into a study. If you are about to write a fitter, a sensor model or a
design criterion, stop -- that is a tool spoke (`tcat-tool-spoke-template`), and this campaign
depends on it.

1. **`tcat-spoke init --kind campaign <your-repo>`** writes the skeleton (no template repository to clone); install (see the workflow for the order: data
   standard, tool standard, campaign standard, `tcat-kinetics`, the tools you run, then
   `pip install -e ".[dev,notebook]"`).
2. **Fill `campaign.json`**: id, title, description, the data spoke(s) by name, the tools you
   run as `{"name": ..., "kind": "tool"}` entries. Then `tcat-campaign pin .` -- it records the
   installed identity of every tool and library. That file is your manifest and your lockfile.
3. **Delete `.tcat/IS_TEMPLATE`.** From then on `tcat-campaign check .` is the gate, locally
   and in CI: valid record, pins satisfied, no `Tool` in `src/`, every committed notebook
   executed clean with a recoverable sha.
4. **Write the recipe** in `src/<campaign>/session.py` (rename the package), and the first
   exhibit in `examples/build_01_*.py` on the kit. Edit builders, never `.ipynb`s. Every
   number the prose asserts is a `S.claim(...)`.
5. **Expensive runs go in `pipeline/`**, writing into a store; notebooks read them back.
6. **Upgrading a tool** is deliberate: install it, `tcat-campaign pin .`, re-execute the
   exhibits that depend on it, commit the record and the notebooks together.

Rules and reasons: `tcat-campaign-standard/CAMPAIGN.md`. The worked example: `tcat-campaign-coox`.
