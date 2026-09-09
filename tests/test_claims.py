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


def test_a_literal_exact_band_is_a_real_claim(capsys):
    """claim("runs ingested", n, 3, 3) fails the day n is not 3. A runtime refusal of
    [v, v] bands broke four correct notebooks; the vacuous form -- a band computed
    from the value -- is indistinguishable at run time and is a source-scan matter."""
    r = ClaimRegister(); r.claim("runs ingested", 3, 3, 3); r.check_claims()
    r2 = ClaimRegister(); r2.claim("runs ingested", 4, 3, 3)
    with pytest.raises(AssertionError):
        r2.check_claims()
