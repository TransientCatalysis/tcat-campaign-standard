# tcat-campaign-standard

**tcat** stands for **Traceable Campaigns, Artifacts and Tools** (born from transient catalysis).

**What a valid campaign is.** The third standard of the framework: `tcat-data-standard` says what
a valid record is, `tcat-tool-standard` what a valid tool is, and this one what a valid
**study** is -- a repository that combines data spokes and tool spokes into science and
implements no tool. `CAMPAIGN.md` is normative.

What the package provides:

| | |
|---|---|
| `tcat_campaign.notebook.Notebook` | the notebook kit: author cells, static pre-flight, the draft rule, execute from a temp file, refuse an uncommitted or moving toolchain |
| `tcat_campaign.claims.ClaimRegister` | every number the prose asserts, re-tested by the last cell |
| `tcat_campaign.record` | `campaign.json` as manifest and lockfile: pins, `repin`, `pin_problems` |
| `tcat-campaign check` | record valid, pins satisfied by the installed toolchain, no `Tool` in `src/`, committed notebooks ran clean with recoverable shas, fingerprint current |
| `tcat-campaign pin` | rewrite the pins from the installed toolchain |

```bash
pip install "git+https://github.com/TransientCatalysis/tcat-data-standard.git@main"
pip install "git+https://github.com/TransientCatalysis/tcat-tool-standard.git@main"
pip install -e ".[dev]"
tcat-campaign check ../tcat-campaign-synth-coox     # any campaign checkout
```

Seeded on 2026-09-09 from the first campaign's notebook kit and its
`Session` claim register, once a second campaign was in sight to share them
(`tcat-tool-standard/ARCHITECTURE.md`, "Names"). Start a campaign with
`tcat-campaign init <new-dir>`. **The worked example** is
[`tcat-campaign-synth-coox`](https://github.com/TransientCatalysis/tcat-campaign-synth-coox), on synthetic data.
**Using the framework outside the collaboration, or in another domain:** [`OUTSIDE-USE.md`](OUTSIDE-USE.md).

MIT. Copyright (c) 2026 A. J. Medford and the TransientCatalysis collaboration.
