#!/usr/bin/env python3
"""The worked example: a full pipeline, end to end, on synthetic data.

    python examples/worked_example.py --store /tmp/tcat-demo

What this proves, and what it does not
--------------------------------------
It uses the REAL machinery -- the real tool contract, the real content-addressed
store, the real provenance writer, the real chain printer. The three tool BODIES
are toy stand-ins defined in this file and labelled as such. The real tools exist
(`tcat-ingest`, `tcat-calibrate-ms`, `tcat-spec`, `tcat-fit`, each its own spoke);
the toys are here so this runs in seconds with only the three standards installed.
For the real tools on synthetic data, end to end, read the example campaign
`tcat-campaign-synth-coox` (tutorial part 4).

So this demonstrates that the infrastructure works: ids are deterministic,
re-running recomputes nothing, provenance chains back to raw including the
calibration and the mechanism, and revising a calibration identifies exactly which
downstream artifacts went stale. It demonstrates nothing whatsoever about catalysis.

The final printout is the deliverable the design was aiming at. If the chain is
complete and readable, provenance was actually recorded rather than merely
intended, and any artifact in the store can be explained.

Pipeline, in the shape the real tools take::

    RAW  = tcat-ingest    --manifest <dataset.json>
    SPEC = tcat-spec      --spec <model-spec.json>        (seeded here; see _seed_spec)
    CONC = tcat-calibrate --in $RAW --in $CAL --param interpolation=hold_constant
    FIT  = tcat-fit       --in $SPEC --in $CONC --param model=microkinetic --param method=laplace
           tcat-provenance --in $FIT --format tree

`model=microkinetic` names the model FAMILY (a registry value); WHICH mechanism is
fitted is the model-spec artifact at input 0, a content hash rather than a name.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
import os
from pathlib import Path

from tcat_tool.sdk.contract import RunContext, Tool, ToolError
from tcat_tool.sdk.store import LocalStore
from tcat_tool.sdk import Ensemble

HERE = Path(__file__).resolve().parent


def _standard_examples() -> Path:
    """Where the data standard's example documents are.

    The synthetic dataset and calibration live in the data standard's examples,
    so there is ONE synthetic dataset in the project rather than two that can
    disagree. That is worth the awkwardness of needing a second checkout.

    They are not package data -- `pip install tcat-data-standard` ships the
    schema tree but not `examples/` -- so having the package is not enough, and
    this looked only at a sibling directory. That works on a developer's machine,
    where every repository sits side by side, and never works in CI, where each
    job checks out one repository. The result was ten errors on every CI run of
    this repository for eleven days, passing locally the whole time.

    So: an explicit override first, for CI and for anyone whose checkouts are not
    siblings; then the sibling convention.
    """
    override = os.environ.get("TCAT_STANDARD_EXAMPLES")
    if override:
        return Path(override).expanduser().resolve()
    return HERE.parent.parent / "tcat-data-standard" / "examples"


STANDARD_EXAMPLES = _standard_examples()


#: The toy tools' own version. They are toys, but they declare an identity like
#: any other implementation -- an example that skipped the requirement would
#: teach people to skip it.
EXAMPLE_VERSION = "0.1.0"


#: The example mechanism: a five-step reversible CO-oxidation model-spec from the
#: data standard's examples. Any microkinetic spec would do; the toy fit reads only
#: its free-parameter names.
SPEC_EXAMPLE = "model-spec-co-ox-reversible.json"


# ======================================================================
# TOY BODIES -- stand-ins for the real tools. Not science.
# ======================================================================


def _calibration_entry(rule: str, entries: list[dict], when: str) -> dict:
    """The calibration entry in force at `when`, read by an interpolation rule.

    A toy of what `tcat-calibrate-ms` does with a time-indexed calibration, in the
    two registry values it is called with here. `hold_constant`: the latest entry
    valid at `when`. `linear`: between two entries, sensitivities blended by time;
    outside them, the same as `hold_constant`. With a single entry both return it,
    which is the property that lets one code path serve a fixed calibration.
    """
    from datetime import datetime

    def stamp(text: str) -> datetime:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))

    ordered = sorted(entries, key=lambda e: stamp(e["valid_from"]))
    target = stamp(when)
    valid = [e for e in ordered if stamp(e["valid_from"]) <= target]
    if not valid:
        raise ToolError(f"calibration entries[].valid_from: no entry is valid at {when}; the first "
                        f"is valid from {ordered[0]['valid_from']}")
    lo = valid[-1]
    later = [e for e in ordered if stamp(e["valid_from"]) > target]
    if rule == "hold_constant" or not later:
        return lo
    if rule != "linear":
        raise ToolError(f"--param interpolation={rule!r}: this example knows hold_constant and linear")
    hi = later[0]
    w = ((target - stamp(lo["valid_from"])).total_seconds()
         / (stamp(hi["valid_from"]) - stamp(lo["valid_from"])).total_seconds())
    channels = {name: {**ch, "sensitivity": (1 - w) * ch["sensitivity"] + w * hi["channels"][name]["sensitivity"]}
                for name, ch in lo["channels"].items() if name in hi["channels"]}
    return {**lo, "valid_from": when, "channels": channels}


def _toy_ingest(ctx: RunContext) -> None:
    """Copy the canonical CSV into the artifact and carry its channel metadata.

    The real tcat-ingest converts an instrument-native file through a named
    converter and validates the result. This one takes an already-canonical CSV,
    and exercises the part that matters here: emitting a canonical artifact with
    an explicit dataset document beside it.
    """
    manifest_path = Path(ctx.args.manifest)
    document = json.loads(manifest_path.read_text(encoding="utf-8"))

    source = manifest_path.parent.parent / document["files"][0]["path"]
    if not source.is_file():
        # The manifest path is relative to the standard's repo root.
        source = STANDARD_EXAMPLES.parent / document["files"][0]["path"]

    shutil.copy2(source, ctx.workdir / "canonical.csv")
    (ctx.workdir / "dataset.json").write_text(
        json.dumps(document, indent=2) + "\n", encoding="utf-8"
    )
    ctx.log(f"  ingested {document['dataset_id']} ({document['files'][0]['rows']} rows)")


def _toy_calibrate(ctx: RunContext) -> None:
    """Apply MS sensitivities to turn ion currents into concentrations.

    Divides each channel by its sensitivity and propagates BOTH the data sigma and
    the calibration sigma. That second term is the part usually dropped, and
    dropping it makes a derived trace look more certain than it is -- so the toy
    does it too, in the crudest possible way (relative errors in quadrature),
    purely to keep the shape honest.

    Reads the calibration through a time-indexed rule (`_calibration_entry`), so
    the single-entry calibration goes through the general path with no special case.
    """
    signal_dir = ctx.store.get(ctx.inputs[0])
    calibration_dir = ctx.store.get(ctx.inputs[1])

    dataset = json.loads((signal_dir / "dataset.json").read_text(encoding="utf-8"))
    calibration = json.loads((calibration_dir / "calibration.json").read_text(encoding="utf-8"))

    rule = ctx.parameters.get("interpolation", "hold_constant")
    when = dataset["time_base"]["t0"]
    entry = _calibration_entry(rule, calibration["entries"], when)
    ctx.log(f"  calibration {calibration['calibration_id']} via {rule} at {when}")

    channels = entry["channels"]
    with open(signal_dir / "canonical.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    signal_names = [c for c in channels if c in rows[0]]
    out_columns = ["time_s"] + [f"{c}_conc" for c in signal_names] + [
        f"{c}_conc_sigma" for c in signal_names
    ]

    with open(ctx.workdir / "concentrations.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(out_columns)
        for row in rows:
            out = [row["time_s"]]
            sigmas = []
            for name in signal_names:
                sens = channels[name]["sensitivity"]
                sens_sigma = channels[name].get("sensitivity_sigma", 0.0)
                value = float(row[name])
                data_sigma = float(row.get(f"{name}_sigma", 0.0))
                conc = value / sens
                # Relative errors in quadrature. Crude, and deliberately visible:
                # the calibration term is the one that gets silently dropped.
                rel = ((data_sigma / value) ** 2 if value else 0.0) + (sens_sigma / sens) ** 2
                sigmas.append(abs(conc) * rel ** 0.5)
                out.append(f"{conc:.6e}")
            out.extend(f"{s:.6e}" for s in sigmas)
            writer.writerow(out)

    derived = {
        **{k: v for k, v in dataset.items() if k not in ("files", "channels", "provenance")},
        "dataset_id": dataset["dataset_id"] + "-conc",
        "layer": "derived",
        "calibration_ref": f"art://{calibration['calibration_id']}",
        "notes": (
            "TOY DERIVED TRACE from examples/worked_example.py. Concentrations, not "
            "ion currents -- note the quantity changed, which is why the sensor model "
            "is a separate cited artifact."
        ),
    }
    (ctx.workdir / "dataset.json").write_text(
        json.dumps(derived, indent=2) + "\n", encoding="utf-8"
    )
    ctx.log(f"  wrote {len(rows)} concentration rows for {', '.join(signal_names)}")


def _toy_fit(ctx: RunContext) -> None:
    """Emit a plausible-shaped uncertainty ensemble. THE NUMBERS ARE MADE UP.

    No solve happens. What this exercises is the input contract the real tcat-fit
    keeps -- the mechanism as a model-spec artifact at input 0, the concentration
    trace at input 1 -- and the ensemble contract: a point estimate plus a sample,
    in the same shape a real sampler would produce, with `method` and
    `method_family` set so nobody mistakes one for the other. The parameter NAMES
    are read from the spec, so the ensemble describes the mechanism it claims to.
    """
    import random

    spec_dir = ctx.store.get(ctx.inputs[0])
    spec = json.loads((spec_dir / "spec.json").read_text(encoding="utf-8"))
    if spec.get("family") != ctx.parameters.get("model", "microkinetic"):
        raise ToolError(f"--param model={ctx.parameters.get('model')!r} does not match the spec's "
                        f"family {spec.get('family')!r}")
    conc_dir = ctx.store.get(ctx.inputs[1])
    with open(conc_dir / "concentrations.csv", newline="", encoding="utf-8") as fh:
        n_rows = sum(1 for _ in fh) - 1

    method = ctx.parameters.get("method", "laplace")
    free = spec["free_parameters"]
    names = [f"log10_{p['name']}" for p in free]
    # The middle of each declared box: an arbitrary centre, not an optimum.
    centre = [round(sum(p["bounds"]) / 2, 2) for p in free]
    # Seeded, so the example is reproducible -- an unseeded ensemble would change
    # the sample file on every run while the artifact id stayed the same, which
    # would break content addressing's central promise.
    rng = random.Random(20260820)
    samples = [[c + rng.gauss(0.0, 0.05) for c in centre] for _ in range(500)]

    ensemble = Ensemble(
        method=method,
        parameter_names=names,
        parameter_units=[p["units"] for p in free],
        parameter_transform="log10",
        point_estimate=centre,
        samples=samples,
        identifiability={
            "identifiable": names[:1],
            "unidentifiable": names[1:],
            "criterion": "none -- these values are fabricated",
            "notes": "TOY. Present to show the field exists; it is what an "
                     "is stated in terms of.",
        },
        notes=(
            f"TOY ENSEMBLE from examples/worked_example.py for {spec['spec_id']}, "
            f"nominally over {n_rows} rows. point_estimate is the middle of each "
            f"declared box, not an optimum. No solve was performed."
        ),
    )
    ensemble.write(ctx.workdir)
    ctx.log(f"  ensemble: {ensemble.n_samples} samples, method={method} "
            f"({ensemble.method_family})")


# ======================================================================
# The tools, assembled from the REAL contract
# ======================================================================


def _ingest_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--manifest", required=True)


def _ingest_hash(args, params):
    document = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    return {
        **params,
        "dataset_id": document.get("dataset_id"),
        "source_sha256": sorted(f["sha256"] for f in document["files"]),
    }


def _ingest_name(args, inputs):
    return json.loads(Path(args.manifest).read_text(encoding="utf-8"))["dataset_id"]


INGEST = Tool(
    spoke="tcat-analysis-example",
    version=EXAMPLE_VERSION,
    name="tcat-ingest", prefix="canon", help="toy ingest",
    run=_toy_ingest, min_inputs=0, max_inputs=0,
    add_arguments=_ingest_args, hashed_parameters=_ingest_hash, artifact_name=_ingest_name,
    notes="TOY BODY from examples/worked_example.py.",
)

CALIBRATE = Tool(
    spoke="tcat-analysis-example",
    version=EXAMPLE_VERSION,
    name="tcat-calibrate", prefix="conc", help="toy calibrate",
    run=_toy_calibrate, min_inputs=2, max_inputs=2,
    notes="TOY BODY from examples/worked_example.py.",
)

def _fit_name(args, inputs):
    """Named for the trace it fits (input 1), as the real tool names its fits."""
    from tcat_tool.sdk.ids import short_name_from

    return short_name_from(inputs[1:], fallback="fit")


FIT = Tool(
    spoke="tcat-analysis-example",
    version=EXAMPLE_VERSION,
    name="tcat-fit", prefix="fit", help="toy fit",
    run=_toy_fit, min_inputs=2, max_inputs=2, artifact_name=_fit_name,
    notes="TOY BODY from examples/worked_example.py. The numbers are fabricated.",
)


def _seed_calibration(store: LocalStore, *, sensitivity_scale: float = 1.0) -> str:
    """Put the example calibration into the store as an artifact.

    In production a calibration arrives from an instrument owner through a spoke.
    Here it is committed directly, with its id recomputed when the sensitivities
    are perturbed -- which is what makes the staleness demonstration below work.
    """
    from tcat_tool.sdk import provenance as prov
    from tcat_tool.sdk.ids import artifact_id

    document = json.loads(
        (STANDARD_EXAMPLES / "calibration-fixed.json").read_text(encoding="utf-8")
    )

    if sensitivity_scale == 1.0:
        # Use the id the document already carries. Recomputing it would invent a
        # second identity for the same artifact -- exactly what content addressing
        # exists to prevent -- and would leave every dataset that cites the
        # example calibration pointing at something that does not exist.
        aid = document["calibration_id"]
    else:
        for channel in document["entries"][0]["channels"].values():
            channel["sensitivity"] *= sensitivity_scale
        document["notes"] = (
            f"REVISED calibration: sensitivities scaled by {sensitivity_scale}. "
            "Stands in for finding an m/z 44 artifact months later."
        )
        aid = artifact_id(
            prefix="cal", name="msq1-synthetic", tool_name="tcat-calibrate",
            tool_version=EXAMPLE_VERSION,
            inputs=[], parameters={"scale": sensitivity_scale, "source": "example"},
        )
        document["calibration_id"] = aid

    if store.exists(aid):
        return aid

    with store.staging() as work:
        (work / "calibration.json").write_text(
            json.dumps(document, indent=2) + "\n", encoding="utf-8"
        )
        prov.write_record(
            prov.build_record(
                artifact_id=aid, tool_name="tcat-calibrate", inputs=[],
                parameters={"scale": sensitivity_scale, "source": "example"},
                durability="durable", site=store.site,
                # A hand-seeded record: the example's version, no source digest,
                # because no tool ran. Absence of the digest means exactly that.
                tool_version=EXAMPLE_VERSION, spoke="tcat-analysis-example",
                notes="Calibration seeded by examples/worked_example.py.",
            ),
            work,
        )
        store.put(work, aid, durability="durable")
    return aid


def _seed_spec(store: LocalStore) -> str:
    """Put the example mechanism into the store as a model-spec artifact.

    The real route is `tcat-spec`, which validates a model-spec document and mints
    it under a content hash of everything but its prose. Seeded by hand here, like
    the calibration, so the example needs no tool spoke installed; the record says
    so and carries no source digest, because no tool ran.
    """
    from tcat_tool.sdk import provenance as prov
    from tcat_tool.sdk.ids import artifact_id

    document = json.loads((STANDARD_EXAMPLES / SPEC_EXAMPLE).read_text(encoding="utf-8"))
    parameters = {"source": "example", "spec_id": document["spec_id"]}
    aid = artifact_id(prefix="spec", name=document["spec_id"], tool_name="tcat-spec",
                      tool_version=EXAMPLE_VERSION, inputs=[], parameters=parameters)
    if store.exists(aid):
        return aid
    with store.staging() as work:
        (work / "spec.json").write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
        prov.write_record(
            prov.build_record(
                artifact_id=aid, tool_name="tcat-spec", inputs=[], parameters=parameters,
                durability="durable", site=store.site,
                tool_version=EXAMPLE_VERSION, spoke="tcat-analysis-example",
                notes="Model-spec seeded by examples/worked_example.py.",
            ),
            work,
        )
        store.put(work, aid, durability="durable")
    return aid


def _run(tool: Tool, argv: list[str]) -> str:
    """Run a tool, capture the single id from stdout, and fail loudly otherwise."""
    import contextlib
    import io

    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = tool.main(argv)
    if code != 0:
        raise SystemExit(f"{tool.name} exited {code}")
    lines = buffer.getvalue().split()
    if len(lines) != 1:
        raise SystemExit(
            f"{tool.name} wrote {len(lines)} things to stdout; the contract allows "
            "exactly one artifact id"
        )
    return lines[0]


def _tree(store_root: str, artifact_id: str, *, extra: list[str] | None = None) -> str:
    """Capture tcat-provenance's output so it can be printed in order.

    Captured rather than left to write straight through, because everything
    explanatory in this script goes to stderr and the tools write to stdout. On a
    pipe those two buffer differently, so without capturing, the interesting
    output all arrives at the end in the wrong order.
    """
    import contextlib
    import io

    from tcat_tool.tools import provenance as provenance_tool

    buffer = io.StringIO()
    argv = ["--in", artifact_id, "--store", store_root, *(extra or [])]
    with contextlib.redirect_stdout(buffer):
        provenance_tool.main(argv)
    return buffer.getvalue()


def _capture(fn, argv: list[str]) -> str:
    """Same, for any tool that prints to stdout."""
    import contextlib
    import io

    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        fn(argv)
    return buffer.getvalue()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--store", default=None, help="store root (default: a temp dir)")
    ap.add_argument("--keep", action="store_true", help="do not delete a temp store")
    args = ap.parse_args(argv)

    import tempfile

    temp = None
    if args.store:
        root = Path(args.store)
    else:
        temp = tempfile.mkdtemp(prefix="tcat-demo-")
        root = Path(temp)

    store = LocalStore(root, site="example")
    manifest = str(STANDARD_EXAMPLES / "dataset-prbs-co-ox.json")
    common = ["--store", str(root)]

    def banner(text: str) -> None:
        print(f"\n{'=' * 70}\n{text}\n{'=' * 70}", file=sys.stderr)

    try:
        banner("1. Plan the pipeline with --dry-run, before doing any work")
        planned = _run(INGEST, ["--dry-run", "--manifest", manifest, *common])
        print(f"tcat-ingest would produce: {planned}", file=sys.stderr)

        banner("2. Run it")
        cal = _seed_calibration(store)
        spec = _seed_spec(store)
        print(f"calibration seeded: {cal}\nmechanism seeded:   {spec}", file=sys.stderr)

        raw = _run(INGEST, ["--manifest", manifest, *common])
        assert raw == planned, "--dry-run must predict the real id, or it cannot plan"
        conc = _run(CALIBRATE, ["--in", raw, "--in", cal,
                                "--param", "interpolation=hold_constant", *common])
        fit = _run(FIT, ["--in", spec, "--in", conc, "--param", "model=microkinetic",
                         "--param", "method=laplace", *common])

        banner("3. THE DELIVERABLE: the full chain back to raw")
        print(_tree(str(root), fit, extra=["--params"]), end="", file=sys.stderr)

        banner("4. Re-run unchanged: identical ids, zero recomputation")
        raw2 = _run(INGEST, ["--manifest", manifest, *common])
        conc2 = _run(CALIBRATE, ["--in", raw2, "--in", cal,
                                 "--param", "interpolation=hold_constant", *common])
        fit2 = _run(FIT, ["--in", spec, "--in", conc2, "--param", "model=microkinetic",
                          "--param", "method=laplace", *common])
        assert (raw2, conc2, fit2) == (raw, conc, fit)
        print("identical ids, every step a cache hit", file=sys.stderr)

        banner("5. Change one parameter: only what depends on it is recomputed")
        conc_linear = _run(CALIBRATE, ["--in", raw, "--in", cal,
                                       "--param", "interpolation=linear", *common])
        print(f"hold_constant -> {conc}", file=sys.stderr)
        print(f"linear        -> {conc_linear}", file=sys.stderr)
        assert conc_linear != conc, "the interpolation rule is part of the identity"
        print("the rule is in the id AND in provenance, so the choice is auditable",
              file=sys.stderr)

        banner("6. Revise the calibration: what just went stale?")
        revised = _seed_calibration(store, sensitivity_scale=1.05)
        print(f"revised calibration: {revised}", file=sys.stderr)
        conc_r = _run(CALIBRATE, ["--in", raw, "--in", revised,
                                  "--param", "interpolation=hold_constant", *common])
        fit_r = _run(FIT, ["--in", spec, "--in", conc_r, "--param", "model=microkinetic",
                           "--param", "method=laplace", *common])
        print(f"re-derived: {conc_r}\n            {fit_r}", file=sys.stderr)

        print("\nEverything downstream of the ORIGINAL calibration -- i.e. what a "
              "revision makes stale:", file=sys.stderr)
        print(_tree(str(root), cal, extra=["--reverse"]), end="", file=sys.stderr)

        banner("7. What is in the store")
        from tcat_tool.tools import store_cli
        print(_capture(store_cli.main, ["--store", str(root), "ls", "--long"]),
              end="", file=sys.stderr)

        print(
            "\nWhat this showed: deterministic ids, free caching, an auditable "
            "parameter choice,\nand a staleness query that names exactly which "
            "artifacts a revised calibration\ninvalidates. The tool bodies were "
            "toys; the infrastructure was real.\n",
            file=sys.stderr,
        )
        return 0
    finally:
        if temp and not args.keep:
            shutil.rmtree(temp, ignore_errors=True)
        elif temp:
            print(f"store kept at {temp}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
