# M06 Data Journalism Studio: source record

- [BLS LAUS program](https://www.bls.gov/lau/) and [published API v1 specification](https://www.bls.gov/developers/api_signature.htm). The official, keyless retrieval uses the BLS v1 read-only POST signature at `api.bls.gov`. The allowed series are Austin MSA `LAUMT481242000000003`, Houston MSA `LAUMT482642000000003`, and the separate national option `LNS14000000`. BLS is the source, not an endorsement. Follow [BLS copyright guidance](https://www.bls.gov/opub/copyright-information.htm), which states that BLS agency data are public domain, with exceptions for previously copyrighted assets. No logos or third-party assets are included.
- Actual Austin/Houston refresh receipt: December 8, 2026 at 21:15:24 UTC, BLS source response SHA-256 `15edcd06fbd075ee5ce99d10742cf5a097a776307fbe2961e9c18a5c10f2b7cd`; normalized CSV SHA-256 `a01ceccfef9107bb5dcd344308a6f627ed65ec375e704cc663898f2862791aaa`. Raw and normalized files are retained privately as evidence, not embedded in this repo. Release dates were not supplied as historical point-in-time evidence. The refresh is reproducible as a **request**, not bit-identical later: upstream observations can revise.
- The original `official/subset.json` remains a hash-verified pinned archive with matching January–September 2026 records and geographic series citations. It is never replaced by a refresh or treated as a current result. The fictional transit article is unrelated to BLS.
- The additional CSV is a documented import interface, not a claim about an external source. Validate rights, geography, measure and adjustment before importing. The Studio rejects incompatible declared units/adjustments, but cannot infer incomparable geographies or measures from unit alone. Review metadata before combining.
- No new dependencies or third-party code added. Existing Node verification is development-only; app code uses Python standard library and native browser HTML/CSS/SVG. Public license/package selection and any publication remain with the owner.

## NOAA statewide monthly temperature (second official provider)

- [NOAA NCEI nClimDiv dataset catalog](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc%3AC00005).
  [Official fixed-width state data documentation](https://www.ncei.noaa.gov/monitoring-content/data/us/climdiv/monthly/current/state-readme.txt)
  identifies states by NCEI codes (Colorado 005, Oklahoma 034, Texas 041), average-temperature
  element 02 and monthly Fahrenheit values. They are area-weighted estimates for whole
  states. They are neither individual weather-station readings nor departures from normal.
  NOAA can revise archived observations. No seal, assets, textual source material or
  outside proprietary content are copied into this repository.
- Actual December 7, 2026 source edition, retrieved December 8 at 22:02:06 UTC. Bounded
  authorized source body 1,255,380 bytes, SHA-256
  `62b2209aefdc21b555bb40f4e51ae27147432099b330fb3493fe378f13d37ed5`.
  The exact first validated accepted projection is the 180-row 2021–2025 slice (three states,
  60 months each); normalized CSV SHA-256
  `2fd890d5583d6d9e6221d04ddfb4ba8b8e4e64b0d98e3336abc770ca900e5481`.
  The source body has the documented 94 content positions plus three trailing padding
  spaces per record. Only selected state/year records are interpreted, content columns
  must match the documentation, and duplicate/malformed selected records fail closed.
- The raw source, normalized slice and acquisition receipt are privately stored together.
  Exact retrospective archive edition is distinct from timestamps for original monthly
  releases, which are not independently supplied in this file. Publication column
  remains blank, and edition context stays in the row notes and narrative.
- NCEI's [archival open-data policy](https://www.ncei.noaa.gov/sites/default/files/2023-12/NCEI%20PD-10-2-02%20-%20Open%20Data%20Policy%20Signed.pdf)
  documents access to applicable U.S. government archive data. This authorized local
  request uses compact numerical projections and credits NOAA NCEI; no publication or
  repository license authorization follows. Tests for malformed target rows and the
  missing sentinel use separate fictional records only.

## Portable verified projections and independent fresh BLS scope

A single actual keyless national-series refresh at **2026-12-09 02:44:24 UTC**
returned 23 observations for BLS **LNS14000000** from 2025–2026, covering
January 2025 through November 2026. October/November 2026 were 4.1%/4.0%.
The documented single national measure is the seasonally adjusted U.S.
civilian unemployment rate, not an area-weighted national projection of
metropolitan observations. BLS response SHA-256
`2625b142a4e908632d7dbf78068b0e2ee4b67dd44c55ec1f0d68f50423f7d4d1`;
normalized CSV `dfaf73fe40b2d5e1e66b8e6b90d5622876d69114b51cea13c4dd33279e85429e`.
The portable package retains the compact original response, receipt and
normalized numbers separately from the old Texas metro appendix. The
app verifies the transformation against the original response at startup.

The packaged NOAA snapshot is the **compact 180-row numerical projection
and exact public-source receipt only**. The exact 1,255,380-byte official
raw response remains in the independently retained local acquisition.
Before packaging, the source parser reproduced the projection from that
body; portable replay pins the derived CSV and receipt, not an invented
new access date or validation of more data than the selected observations.
To revalidate the whole original provider response use its matching
`--noaa-snapshot` directory. Both official authorities are attributed;
no brand artwork, raw external credentials, personal records, private
operator notes, or permission to publish are bundled.
