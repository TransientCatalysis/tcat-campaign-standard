"""A campaign pins third-party Python packages (schema 0.11.0).

Requested for the discopt campaign: discopt is versioned `0.17.1.dev0` (PEP 440,
not semver), and its plugins discopt-doe and discopt-mkm install as namespace
subpackages, `discopt.doe` and `discopt.mkm`, inside discopt's own directory.
Before this, a library pin could be imported only as its name with '-' -> '_'
and versioned only by a `__version__` literal the plugins do not have.

Every package here is built in tmp_path, never discopt itself: these tests are
about the mapping and the identity, and must not depend on a solver's wheels.
"""

from __future__ import annotations

import importlib
import sys

import pytest

from tcat_campaign import record as rec
from tcat_data import validate_campaign
from tcat_data.spoke import normalised_source_digest


def _dist_info(site, dist, version):
    """The metadata an installer writes: what importlib.metadata reads."""
    info = site / f"{dist.replace('-', '_')}-{version}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {dist}\nVersion: {version}\n")


@pytest.fixture
def site(tmp_path, monkeypatch):
    """A directory on sys.path holding `fakeopt` 0.17.1.dev0 (a regular package with
    a `__version__`) with the plugin `fakeopt-doe` 0.2.3 installed INTO it as
    `fakeopt/doe` with no `__version__` -- the discopt / discopt-doe layout."""
    site = tmp_path / "site"
    (site / "fakeopt" / "doe").mkdir(parents=True)
    (site / "fakeopt" / "__init__.py").write_text('__version__ = "0.17.1.dev0"\n')
    (site / "fakeopt" / "core.py").write_text("def solve():\n    return 1\n")
    (site / "fakeopt" / "doe" / "__init__.py").write_text("from .design import design\n")
    (site / "fakeopt" / "doe" / "design.py").write_text("def design():\n    return 2\n")
    _dist_info(site, "fakeopt", "0.17.1.dev0")
    _dist_info(site, "fakeopt-doe", "0.2.3")
    monkeypatch.syspath_prepend(str(site))
    importlib.invalidate_caches()
    yield site
    for name in [m for m in sys.modules if m == "fakeopt" or m.startswith("fakeopt.")]:
        del sys.modules[name]


def _record(*pins, schema="0.11.0"):
    return {"schema_version": schema, "campaign_id": "test-campaign", "title": "A test campaign",
            "description": "Does the lockfile hold?", "status": "active",
            "artifacts": [{"ref": "fit-x-2026-09-09-000000", "kind": "artifact", "role": "the fit"}],
            "spokes": ["tcat-data-test", *pins]}


PLUGIN = {"name": "fakeopt-doe", "kind": "library", "import": "fakeopt.doe"}
PARENT = {"name": "fakeopt", "kind": "library"}


def test_a_plugin_pin_is_checked_against_the_subpackage_its_import_names(site):
    (pin,) = rec.current_pins(_record(PLUGIN))
    assert pin["digest"][:8] == normalised_source_digest(site / "fakeopt" / "doe")[0][:8]
    assert rec.pin_problems(_record(pin)) == []


def test_a_plugin_without_a_version_literal_is_versioned_from_its_distribution(site):
    """discopt.doe and discopt.mkm declare no `__version__`; without the metadata
    fallback they would pin as 'unknown', which the schema refuses and no later
    install could ever match."""
    (pin,) = rec.current_pins(_record(PLUGIN))
    assert pin["version"] == "0.2.3"


def test_without_its_import_a_plugin_pin_is_not_found(site):
    """The derived name, fakeopt_doe, is not a package; the check must say so
    rather than pin something else."""
    pin = {"name": "fakeopt-doe", "kind": "library", "version": "0.2.3", "digest": "00000000"}
    problems = rec.pin_problems(_record(pin))
    assert problems and "not installed" in problems[0]


def test_a_pep440_version_is_pinned_as_written_and_validates(site):
    (pin,) = rec.current_pins(_record(PARENT))
    assert pin["version"] == "0.17.1.dev0"
    record = _record(pin)
    assert validate_campaign(record).ok, validate_campaign(record).render()
    assert rec.pin_problems(record) == []


def test_a_pep440_pin_that_is_not_the_installed_version_is_named(site):
    (pin,) = rec.current_pins(_record(PARENT))
    problems = rec.pin_problems(_record({**pin, "version": "0.17.0"}))
    assert problems and "pinned 0.17.0+" in problems[0] and "installed 0.17.1.dev0+" in problems[0]


def test_repin_keeps_a_pins_import(site):
    """`tcat-campaign pin` rewrites version and digest from the install; the import
    name is the record's statement of what to check, and dropping it would make
    the next check look for a package that does not exist."""
    repinned = rec.repin(_record({**PLUGIN, "notes": "design of experiments"}))
    (pin,) = rec.pins(repinned)
    assert pin["import"] == "fakeopt.doe" and pin["notes"] == "design of experiments"
    assert validate_campaign(repinned).ok, validate_campaign(repinned).render()
    assert rec.pin_problems(repinned) == []


def test_a_subpackage_of_a_namespace_parent_is_found(tmp_path, monkeypatch):
    """PEP 420: the parent directory has no `__init__.py` at all, as when only
    plugins are installed under a shared prefix."""
    site = tmp_path / "ns"
    (site / "nsopt" / "mkm").mkdir(parents=True)
    (site / "nsopt" / "mkm" / "__init__.py").write_text("x = 1\n")
    _dist_info(site, "nsopt-mkm", "0.2.3")
    monkeypatch.syspath_prepend(str(site))
    importlib.invalidate_caches()
    try:
        have = rec.installed_identity({"name": "nsopt-mkm", "kind": "library", "import": "nsopt.mkm"})
        assert have == f"0.2.3+{normalised_source_digest(site / 'nsopt' / 'mkm')[0][:8]}"
    finally:
        for name in [m for m in sys.modules if m == "nsopt" or m.startswith("nsopt.")]:
            del sys.modules[name]


def test_a_tcat_library_pin_without_import_still_derives_its_name():
    """Every pin written before 0.11.0 has no `import`; it must mean what it meant."""
    assert rec.import_name({"name": "tcat-kinetics", "kind": "library"}) == "tcat_kinetics"
    assert rec.import_name({"name": "discopt-doe", "kind": "library", "import": "discopt.doe"}) == "discopt.doe"


def test_an_identity_splits_on_its_last_plus():
    """A PEP 440 local label carries a '+' of its own; the digest never does."""
    assert rec.split_identity("0.17.1.dev0+g1a2b3c+deadbeef") == ("0.17.1.dev0+g1a2b3c", "deadbeef")
    assert rec.split_identity("0.5.0+68585926") == ("0.5.0", "68585926")
