"""M06 sourced story selection, offline from a fixed BLS vintage."""
import argparse,csv,hashlib,html,io,json,re,sys
from decimal import Decimal
from pathlib import Path

VINTAGE="2026-12-08"
MONTHS=tuple(f"2026-{n:02d}" for n in range(1,10))
PIN="ab46c867f5ce283f7d3481e285ae72eeafef2e9dd86060db60648307b713de64"
DATA=Path(__file__).with_name("official")/"subset.json"
SERIES={"austin":"LAUMT481242000000003","houston":"LAUMT482642000000003"}
SCOPE="BLS Local Area Unemployment Statistics (LAUS), metropolitan statistical areas, not seasonally adjusted; unemployment as a percent of each metro's civilian labor force, place of residence. Matched months in this pinned vintage only."
LIMIT="Descriptive only, not jobs available, hiring prospects, causes, current conditions or a forecast. These are metro, not city, boundaries. Calendar changes may reflect seasonality, estimates can be revised, and October is excluded."
FIELDS=("period","austin_pct","houston_pct","houston_minus_austin_pp")

def source():
    b=DATA.read_bytes()
    if hashlib.sha256(b).hexdigest()!=PIN:raise ValueError("Pinned official fixture hash does not match.")
    d=json.loads(b)
    for k,s in SERIES.items():
        if d[k]["series"]!=s or d[k]["access_date_utc"]!=VINTAGE or tuple(d[k]["rates_pct"])!=MONTHS:
            raise ValueError("Official vintage metadata does not match.")
    return d

def gap_limit(value):
    if not re.fullmatch(r"[0-9](?:\.[0-9])?",value):
        raise ValueError("Minimum gap must be 0 to 9.9 percentage points, with at most one decimal.")
    return Decimal(value)

def select(priv,start,end,limit,order):
    if start not in MONTHS or end not in MONTHS or start>end:
        raise ValueError("Use an ordered range within 2026-01 through 2026-09.")
    rows=[]; in_range=[m for m in MONTHS if start<=m<=end]
    for m in in_range:
        a=Decimal(priv["austin"]["rates_pct"][m]);h=Decimal(priv["houston"]["rates_pct"][m])
        gap=h-a
        if limit is None or gap>=limit:
            rows.append(dict(period=m,austin_pct=f"{a:.1f}",houston_pct=f"{h:.1f}",houston_minus_austin_pp=f"{gap:+.1f}"))
    if not rows:raise ValueError("No matched months meet these filters.")
    if order=="gap-desc":rows.sort(key=lambda x:(-Decimal(x["houston_minus_austin_pp"]),x["period"]))
    elif order=="gap-asc":rows.sort(key=lambda x:(Decimal(x["houston_minus_austin_pp"]),x["period"]))
    elif order=="month-desc":rows.reverse()
    gaps=[Decimal(x["houston_minus_austin_pp"]) for x in rows]
    count=sum(g>0 for g in gaps)
    pct=lambda x:f"{x:+.1f}"
    return {"scope":SCOPE,"limitations":LIMIT,"vintage_utc":VINTAGE,"seasonal_adjustment":"not seasonally adjusted",
       "source_subset_sha256":PIN,"selection":{"start":start,"end":end,"minimum_gap_pp":None if limit is None else f"{limit:.1f}",
        "sort":order,"matched_before_gap_filter":len(in_range),"selected":len(rows)},
       "observation":f"Houston's published rate was higher in {count} of {len(rows)} selected months. The gap across those selected months ranged from {pct(min(gaps))} to {pct(max(gaps))} percentage points.",
       "sources":{k:{n:v for n,v in d.items() if n!="rates_pct"} for k,d in priv.items()},
       "data":rows}

def report(result):
    esc=lambda v:html.escape(str(v),quote=True)
    s=result["selection"]
    rows="".join("<tr><th scope='row'>"+esc(x["period"])+"</th>"+"".join("<td>"+esc(x[k])+"</td>" for k in FIELDS[1:])+"</tr>" for x in result["data"])
    sources="".join(f'<li><a href="{esc(v["url"])}">{esc(v["label"])}</a> · {esc(v["series"])} · table {esc(v["table_id"])}</li>' for v in result["sources"].values())
    limit="none" if s["minimum_gap_pp"] is None else s["minimum_gap_pp"]+" pp"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>M06 · Austin and Houston: matched metro unemployment rates</title>
<style>body{{font:17px/1.55 system-ui;color:#172033;max-width:65rem;margin:1.5rem auto;padding:0 1rem}}.scroll{{overflow:auto}}:focus-visible{{outline:3px solid #1d4ed8}}th,td{{padding:.4rem;text-align:left;border-bottom:1px solid #aab1be}}code{{overflow-wrap:anywhere}}</style></head>
<body><main><h1>Austin and Houston: what the matched metro months show</h1><p><strong>Pinned BLS vintage: {VINTAGE} UTC · not seasonally adjusted</strong></p>
<p>{esc(SCOPE)}</p><p>{esc(result["observation"])}</p><p>Selection: {esc(s["start"])} through {esc(s["end"])}; {s["selected"]} of {s["matched_before_gap_filter"]} matched months; minimum Houston minus Austin gap: {esc(limit)}; order: {esc(s["sort"])}.</p>
<div class="scroll" role="region" aria-label="Scrollable matched-month rates" tabindex="0"><table><caption>Selected BLS observations and calculated gap</caption><thead><tr>
<th scope="col">Month</th><th scope="col">Austin (%)</th><th scope="col">Houston (%)</th><th scope="col">Houston minus Austin (percentage points)</th></tr></thead><tbody>{rows}</tbody></table></div>
<h2>Sources and limits</h2><p>{esc(LIMIT)}</p><ul>{sources}</ul><p>Compact official subset SHA-256: <code>{PIN}</code></p></main></body></html>
"""

def csv_export(result):
    out=io.StringIO(newline="")
    metadata=("vintage_utc","seasonal_adjustment","austin_series","houston_series","source_subset_sha256")
    write=csv.DictWriter(out,fieldnames=(*FIELDS,*metadata),lineterminator="\n")
    write.writeheader()
    for r in result["data"]:
        write.writerow({**r,"vintage_utc":VINTAGE,"seasonal_adjustment":result["seasonal_adjustment"],"austin_series":SERIES["austin"],"houston_series":SERIES["houston"],"source_subset_sha256":PIN})
    return out.getvalue()

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start",choices=MONTHS,default=MONTHS[0]);p.add_argument("--end",choices=MONTHS,default=MONTHS[-1])
    p.add_argument("--min-gap-pp",help="Keep months with a Houston minus Austin gap at or above this (example: 1.1).")
    p.add_argument("--sort",choices=("month-asc","month-desc","gap-asc","gap-desc"),default="month-asc")
    p.add_argument("--format",choices=("html","json","csv"),default="html")
    a=p.parse_args(argv)
    try:
        d=select(source(),a.start,a.end,None if a.min_gap_pp is None else gap_limit(a.min_gap_pp),a.sort)
        out=(report(d) if a.format=="html" else csv_export(d) if a.format=="csv" else json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False)+"\n")
    except (OSError,ValueError) as e:p.exit(2,f"M06: {e}\n")
    sys.stdout.write(out)
if __name__=="__main__":main()
