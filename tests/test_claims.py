import pytest

from tcat_campaign.claims import ClaimRegister


def test_a_drifted_claim_fails_the_notebook(capsys):
    r = ClaimRegister(); r.claim("R2 at 186 C", 0.91, 0.90, 0.92); r.claim("tau", 24, 20, 23)
    with pytest.raises(AssertionError, match="1 prose claim"):
        r.check_claims()


def test_matching_claims_report_their_count(capsys):
    r = ClaimRegister(); r.claim("a", 1.0, 0.5, 1.5); r.claim("b", 2, 2, 3)
    r.check_claims()
    assert "all 2 prose claims match" in capsys.readouterr().out


def test_a_claim_that_bands_its_own_value_is_refused():
    r = ClaimRegister()
    with pytest.raises(ValueError, match="bands its own value"):
        r.claim("vacuous", 7, 7, 7)
