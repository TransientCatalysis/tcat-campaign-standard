# The tutorials

Four parts, for everyone on the project — at the bench or at the keyboard. Parts
1–3 run on any laptop with the three standards installed, on synthetic data, in
about twenty minutes each; part 4 is a reading guide to the worked example campaign.

| | | |
|---|---|---|
| 1 | [`tutorial_01_the_pipeline.ipynb`](tutorial_01_the_pipeline.ipynb) | what the pipeline does: derived ids, identity from the source, provenance back to raw, staleness as a query |
| 2 | [`tutorial_02_the_shape.ipynb`](tutorial_02_the_shape.ipynb) | why it is shaped like this: three standards, four kinds of repository, what gets hashed, the five state fields |
| 3 | [`tutorial_03_make_a_spoke.ipynb`](tutorial_03_make_a_spoke.ipynb) | make a data spoke, a tool spoke and a campaign — one command each, **or §4: hand the whole job to a coding agent and type no code at all** |
| 4 | [`tutorial_04_the_real_thing.md`](tutorial_04_the_real_thing.md) | the real tools in a whole campaign: a reading guide to `tcat-campaign-synth-coox` |

They live here, in the campaign standard, because this is the top of the stack:
the tutorials describe data, tools and campaigns together, and their builders run
on the notebook kit every campaign uses (`tcat_campaign.notebook.Notebook`) — the
same static pre-flight, committed-toolchain refusal, draft-on-`--no-execute` and
claim register a real exhibit gets. Until 2026-09-09 they lived in the tool
standard with three private copies of those guards.

**Edit a builder, never an `.ipynb`.** `python examples/build_tutorial_02.py`
authors and executes; `--no-execute` authors a `.draft.ipynb` only.
`worked_example.py` holds the toy tools parts 1 and 2 run; they are toys on
purpose (see part 1) and are the only tool implementations this standard carries.
