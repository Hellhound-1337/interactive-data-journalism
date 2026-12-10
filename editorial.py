"""M06 number-check and local edition selection, independent of rendering."""
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime
import hashlib
from html import escape
import json
from pathlib import Path

NOAA_CSV='2fd890d5583d6d9e6221d04ddfb4ba8b8e4e64b0d98e3336abc770ca900e5481'
NOAA_SOURCE='62b2209aefdc21b555bb40f4e51ae27147432099b330fb3493fe378f13d37ed5'
NOAA_RECEIPT='35fb6894ed2b7d48765857e33dc23be0fd0d63742e13eb5295c6563ceec8c93d'
NOV_NATIONAL='dfaf73fe40b2d5e1e66b8e6b90d5622876d69114b51cea13c4dd33279e85429e'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def bundled_noaa(root):
    """Use only the small, source-derived projection already reconciled against raw NOAA."""
    pin=Path(root)/'official'/'noaa-20261207'
    with (pin/'observations.csv').open('rb') as f:
        normalized=f.read(256*1024+1)
    with (pin/'receipt.json').open('rb') as f:
        raw_receipt=f.read(8193)
    if len(raw_receipt)>8192 or sha(normalized)!=NOAA_CSV or sha(raw_receipt)!=NOAA_RECEIPT:
        raise ValueError('Bundled NOAA projection did not match the approved data pin.')
    meta=json.loads(raw_receipt)
    if (meta.get('source_sha256')!=NOAA_SOURCE or meta.get('observations_sha256')!=NOAA_CSV
        or meta.get('schema')!='noaa-nclimdiv-state-average-temperature-v1'
        or meta.get('source_url')!='https://www.ncei.noaa.gov/monitoring-content/data/us/climdiv/monthly/current/climdiv-tmpcst-v1.0.0-20261207'
        or meta.get('edition_slug')!='20261207' or meta.get('edition_date')!='2026-12-07'
        or meta.get('retrieved_utc')!='2026-12-08T22:02:06.208711+00:00'
        or meta.get('geographies')!=['texas','oklahoma','colorado']
        or meta.get('series')!=['CLIMDIV-041-TAVG','CLIMDIV-034-TAVG','CLIMDIV-005-TAVG']
        or (meta.get('first_year'),meta.get('last_year'))!=(2021,2025)):
        raise ValueError('Bundled NOAA projection source/coverage receipt changed.')
    return normalized,meta


def expected_baseline(loader,root):
    got=loader(Path(root)/'official'/'bls-national-20261209')
    if sha(got[0])!=NOV_NATIONAL:
        raise ValueError('Bundled BLS refresh did not match the retained national observations.')
    return got


def activate_candidate(previous,candidate,loader,provider):
    """A new explicit candidate may be used this run; never mutate a stored edition."""
    if candidate is None:
        return previous,None
    try:
        new=loader(candidate)
        prev=previous[1]
        now=new[1]
        if set(prev['series'])!=set(now['series']):
            raise ValueError('different geography/series scope')
        if all(k in d for k in ('first_year','last_year') for d in (prev,now)) and (
                now['first_year']>prev['first_year'] or now['last_year']<prev['last_year']):
            raise ValueError('candidate request narrows the prior date range')
        old_timestamp=datetime.fromisoformat(prev['retrieved_utc'])
        new_timestamp=datetime.fromisoformat(now['retrieved_utc'])
        if new_timestamp<old_timestamp or now.get('edition_date','')<prev.get('edition_date',''):
            raise ValueError('older supplied source')
        if sha(new[0])==sha(previous[0]):
            return previous,f'{provider}: candidate matched the last-good observation bytes. The existing edition remains selected.'
    except (OSError,ValueError,TypeError,KeyError,OverflowError,AttributeError,RecursionError):
        return previous,f'{provider}: candidate could not verify as the same source scope and a nonolder edition. Kept the last verified local source.'
    return new,f'{provider}: explicitly supplied same-scope candidate verified. Existing files and saved stories were not overwritten.'


def denominator(series,selected,months,gaps):
    """Report disjoint coverage buckets, and an unweighted mean of observed paired gaps."""
    counts=[]
    for key in selected:
        source=series[key]['rows']
        available=sum(p in source and source[p][0] is not None for p in months)
        blank=sum(p in source and source[p][0] is None for p in months)
        counts.append((available,blank,len(months)-available-blank))
    valid=[v for v in gaps if v is not None]
    sample_mean=(sum(valid,Decimal(0))/len(valid)).quantize(Decimal('0.001'),rounding=ROUND_HALF_UP) if valid else None
    return dict(counts=counts,paired_months=len(valid),mean_matched_gap=sample_mean)


def render_denominators(r):
    d=r['denominator']
    rows=[]
    for label,counts in zip((t[1] for t in r['sources']),d['counts'],strict=True):
        rows.append(f'<tr><th scope="row">{escape(label)}</th><td>{counts[0]}</td><td>{counts[1]}</td><td>{counts[2]}</td></tr>')
    comparative=''
    if len(r['sources'])==2:
        v=d['mean_matched_gap']
        unit='percentage points' if r['unit']=='percent' else {'deg-f':'°F','usd':'USD','count':'count units','index':'index units'}[r['unit']]
        paired= ('Mean paired gap is withheld because no calendar month reports both values.' if v is None else
          f'Mean paired gap: <strong>{v} {unit}</strong>, rounded to three decimals from {d["paired_months"]} matched calendar months.')
        comparative=f'<p>{paired} Each matched month has equal weight: this is not a population-weighted, pooled regional, annual, or causal estimate.</p>'
    return f'''<section aria-labelledby="denominator-audit"><h2 id="denominator-audit" tabindex="-1">Verify the observation denominator</h2>
<p>Each row reconciles to the {len(r["rows"])} calendar months shown. A reported zero is a number. A blank and a month absent from the source are both missing, not zeros.</p>
<div class="scroll" tabindex="0" role="region" aria-label="Observation coverage"><table><caption>Observation coverage by selected series</caption>
<thead><tr><th scope="col">Series</th><th scope="col">Reported</th><th scope="col">Explicitly blank</th><th scope="col">No source row</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
{comparative}</section>'''
