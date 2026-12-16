# Interactive Data Journalism

Select October through December 2026 in the saved U.S. civilian unemployment series (`LNS14000000`). The line stops in November. Follow the two available values from the chart into the export and check what happens when a replacement edition fails validation.

## Run locally

From the repository root with Python 3.12, run the focused test, then start the browser demo.

```sh
python3.12 -B -m unittest discover -s . -p 'test_forge_studio.py' -v
python3.12 -B studio.py --port 0
```

Open `/sources` at the printed address, use the bundled BLS edition, select October through December and compare the graph, rows and exports. Optionally compare the separate NOAA example. Stop with Ctrl+C. No refresh, credentials, publisher permissions or raw acquisition archive is required for the local preview.

## How the studio handles revisions

**Data path.** A source receipt and normalized observations define the edition → the editor chooses compatible series and date bounds → the snapshot yields one story with linked rows, HTML, CSV and a provenance reference. The studio keeps units and adjustment metadata attached, and leaves a missing date blank instead of inventing a zero. A staged update is checked before activating it, leaving the previously verified edition usable if the replacement fails. Compare like measures and windows; even identical units do not make separate geographies or release vintages equivalent.

**Validation and correction.** In the bundled U.S. [BLS national series](https://www.bls.gov/developers/api_signature.htm), two available observations give October 2026 at 4.1% and November at 4.0%; December is missing from that specific snapshot. The archive therefore supports a comparison of the two available observations only, not a three-month trend. Independent replay matched four output artifacts byte for byte and checked that an invalid update left the old edition in place. The separate [NOAA nClimDiv](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc%3AC00005) path compares named statewide time series, not population-weighted exposure or causal effects. Agency revisions can change later fetches, so a fresh retrieval is not identical to replay.

[Case study and screenshots · private access](https://app.notion.com/p/43298b9d18098149aaaec7738f7bf21e)

## Sources and redistribution

Private review snapshot; no public distribution license is granted here.

Included references: [DATA_SOURCES.md](DATA_SOURCES.md), [SOURCE-NOTEBOOK.md](SOURCE-NOTEBOOK.md).
