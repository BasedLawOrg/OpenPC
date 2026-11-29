# Open P.C. — California Criminal Law Toolkit

A free, open-source toolkit for California criminal law practice. It's one
self-contained HTML file that works offline: search California charges, see how
each is classified and sentenced, and calculate custody credits and deadlines.
No server, no sign-in, and nothing you enter leaves your device.

**Live app:** <https://openpc.netlify.app>

> ⚖️ **Not legal advice.** Open P.C. is a reference and estimation tool.
> Statutes, credit formulas and court holiday schedules change; always verify
> against current law, official CALCRIM instructions and local court rules.

## What it does

| Tab | What it does |
|-----|--------------|
| **Search** | Find a code section by number, description, category or attribute. |
| **Charges** | The charge list: severity, serious / violent / strike flags, wobblers, PC 1170(h) eligibility and sentence ranges. |
| **Detail** | One charge in full, with the statute text and the reasons behind its flags. |
| **Last Days** | Deadlines counted forward or backward (CCP 12c) around court holidays, including PC 825 arraignment, PC 1382, CRC 4.111 motions, PC 1050(b), CRC 8.308 and 8.853 appeals, and WIC 657. |
| **Custody** | Custody credits, with the rate following the charge's violent-felony status (PC 2933.1(c)). |

## Data

- **Charges:** California DOJ Law Enforcement Code Tables (refreshed 2026-11-27)
- **Statute text:** California Legislative Information bulk export (refreshed 2026-11-27)
- **Corrections and additions:** hand-verified fixes and added rows in
  `openpc-pipeline/data/`, each with its statutory basis. Open questions for
  attorney review are in [`openpc-pipeline/REVIEW.md`](openpc-pipeline/REVIEW.md).

## Using it

Open `OpenPC.html` in any modern browser — it runs offline — or use the
[hosted copy](https://openpc.netlify.app).

## Rebuilding the data

The data block inside `OpenPC.html` is built by the pipeline in
[`openpc-pipeline/`](openpc-pipeline/README.md) (Python 3.10+, standard library
only). From that folder:

```bash
python3 tools/rebuild.py --check --strict
```

GitHub Actions runs that check and the pipeline tests on every push to `main`
and every pull request.

## Deployment

Netlify deploys every push to `main`. Its build copies `OpenPC.html` to
`public/index.html` and publishes only `public/`, so the pipeline and its data
files aren't served from the site.

## License

- **Code and documentation:** MIT — see [`LICENSE`](LICENSE)
- **Data:** CC BY 4.0 — see [`LICENSE-DATA.md`](LICENSE-DATA.md). Statute text
  and DOJ code tables are not claimed.
