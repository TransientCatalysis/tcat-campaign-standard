"""The claim register: every number the prose asserts, re-tested by the last cell.

A number in a markdown cell is a COPY, and copies go stale silently -- a notebook
once carried an R2 range in its prose that contradicted the table beside it, and a
whole section arguing from a design ranking that re-execution had replaced. A
markdown cell cannot compute, so every RESULT the prose states is registered with
`claim(what, value, lo, hi)` and `check_claims()` FAILS the notebook on drift.

The band is set from the executed value and the prose written to match it, never
the reverse; a caveat whose defect is fixed is deleted, not re-banded; and a band
that is the value itself cannot fail and is refused.
"""

from __future__ import annotations


class ClaimRegister:
    def __init__(self):
        self.claims: list[dict] = []

    def claim(self, what: str, value, lo, hi) -> None:
        """Register a number the prose asserts; `check_claims` re-tests it."""
        value = float(value)
        if float(lo) == float(hi) == value and lo == hi:
            # `claim(x, v, v, v)` cannot fail: it bands the value with itself.
            raise ValueError(f"claim {what!r} bands its own value {value}; give a real band")
        self.claims.append({"claim": what, "computed": value, "band": f"[{lo}, {hi}]",
                            "ok": bool(float(lo) <= value <= float(hi))})

    def check_claims(self):
        """Print the register and FAIL the notebook if any prose claim drifted.
        Returns a pandas DataFrame when pandas is available (a notebook displays
        it), else the list of rows."""
        rows = self.claims
        try:
            import pandas as pd
            table = pd.DataFrame(rows)
            print(table.to_string(index=False))
            bad = table[~table.ok]
            n_bad = len(bad)
            bad_text = bad.to_string(index=False)
            result = table
        except ImportError:
            for r in rows:
                print(f"{'ok ' if r['ok'] else 'BAD'} {r['claim']}: {r['computed']} in {r['band']}")
            bad_rows = [r for r in rows if not r["ok"]]
            n_bad = len(bad_rows)
            bad_text = "\n".join(str(r) for r in bad_rows)
            result = rows
        if n_bad:
            raise AssertionError(f"{n_bad} prose claim(s) drifted:\n{bad_text}")
        print(f"\nall {len(rows)} prose claims match the executed values")
        return result
