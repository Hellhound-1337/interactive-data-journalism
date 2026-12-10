"""Loopback-only M06 studio: inspect, compare and export documented monthly series."""
import argparse
from collections import defaultdict
import csv
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from pathlib import Path
import re
from urllib.parse import parse_qs

import bls_refresh
import editorial
import noaa_refresh
import story
import saved_story

ROOT = Path(__file__).resolve().parent
MONTH = re.compile(r"(?:19[0-9]{2}|20[0-9]{2})-(?:0[1-9]|1[0-2])")
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
NUMBER = re.compile(r"[+-]?[0-9]{1,12}(?:\.[0-9]{1,6})?")
MAX_CSV, MAX_POST = 256*1024, 800_000
MAX_ROWS, MAX_PERIODS = 3000, 120
FORM = {"mode","data","primary","comparison","start","end","chart","title","annotation_period","annotation","output"}
POLICY="default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
UNITS = {"percent":"%", "index":"index", "count":"count", "usd":"USD", "custom":"declared unit", "deg-f":"°F"}
ADJUST = {"unadjusted","seasonally-adjusted","not-applicable"}
CSS = """
*{box-sizing:border-box}body{margin:auto;padding:clamp(.75rem,4vw,2rem);max-width:75rem;background:#f4f4ef;color:#1e2921;font:1rem/1.48 system-ui}
a{color:#14553e}header,section,form{padding:clamp(1rem,3vw,1.8rem);margin-bottom:1rem;border:1px solid #a9baaa;border-radius:.75rem;background:#fff}
header{background:#1d372c;color:#fff}header a{color:#c8f4d3}
h1{font-size:clamp(1.6rem,4.5vw,2.7rem);line-height:1.08;margin:.25rem 0 .6rem}
p,h2,h3{margin:.3rem 0 .65rem;overflow-wrap:anywhere}.eyebrow{font-size:.8rem;text-transform:uppercase;letter-spacing:.13em}
label{display:block;font-weight:700;margin:.55rem 0 .2rem}select,input,textarea,button{font:inherit;padding:.45rem;border:1px solid #6c8579;border-radius:.3rem;max-width:100%}
textarea,input[type=file]{display:block;width:100%;min-width:0}button{background:#215c43;color:#fff;font-weight:700;padding:.55rem .8rem;min-height:2.5rem}
.controls{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,14rem),1fr));gap:.2rem 1rem;margin-bottom:.75rem}
.buttons,.legend{display:flex;gap:.5rem 1rem;flex-wrap:wrap}.error{color:#8e1729;border-left:4px solid;padding:.4rem}
:focus-visible{outline:3px solid #1d6b51;outline-offset:3px}
.scroll{overflow:auto;max-width:100%}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{text-align:left;border-bottom:1px solid #b7c5bc;padding:.5rem;overflow-wrap:anywhere}
caption{font-weight:750;text-align:left;margin-bottom:.3rem}.skip{position:absolute;left:-100rem}.skip:focus{position:static;display:inline-block;padding:.5rem}svg{width:100%;max-height:27rem;display:block}
figure{margin:0}figcaption,code{overflow-wrap:anywhere}.legend span{border-left:.6rem solid;padding-left:.4rem}
.audit{font-size:.9rem}
"""
JS = b"""'use strict';
const picker=document.querySelector('#pick'), data=document.querySelector('#data'), mode=document.querySelector('#mode'),
  msg=document.querySelector('#file-status');
picker.hidden=false;
picker.addEventListener('change', async () => {
  const file=picker.files[0]; if(!file) return;
  mode.value='upload'; data.value='';
  if(file.size>262144){msg.textContent='Choose a CSV no larger than 256 KiB.';return;}
  try{
    const text = new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
    if(picker.files[0]===file){data.value=text;msg.textContent='CSV loaded locally. Choose Build story.';}
  }catch(_){msg.textContent='This file is not valid UTF-8.';}
});"""


def fail(s):
    raise ValueError(s)


def clean(s, limit, label):
    if not isinstance(s,str) or len(s)>limit or any(ord(c)<32 or ord(c)==127 for c in s):
        fail(f"Invalid {label}.")
    return s.strip()


def iso(s, label):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",s):
        fail(f"Invalid {label}; use YYYY-MM-DD.")
    return date.fromisoformat(s)


def parse(blob):
    if not blob or len(blob)>MAX_CSV:
        fail("Provide a CSV up to 256 KiB.")
    rows = csv.reader(io.StringIO(blob.decode("utf-8-sig"),newline=""),strict=True)
    if tuple(next(rows, [])) != bls_refresh.FIELDS:
        fail("CSV header must match the documented monthly schema.")
    series, skipped, duplicates = {}, 0, 0
    for number, row in enumerate(rows,1):
        if number>MAX_ROWS or len(row)!=len(bls_refresh.FIELDS):
            fail("CSV has too many rows or incorrect column count.")
        source,key,label,unit,adjust,period,value,published,retrieved,note = (
            clean(field,160,k) for k,field in zip(bls_refresh.FIELDS,row))
        if (not source or not TOKEN.fullmatch(key) or not label or unit not in UNITS or adjust not in ADJUST
            or not MONTH.fullmatch(period)):
            fail("Invalid series ID, unit, adjustment, label, source, or YYYY-MM period.")
        for known, date_label in ((published,"publication date"), (retrieved,"retrieval date")):
            if known:
                if iso(known,date_label)>datetime.now(timezone.utc).date() or known[:7]<period:
                    fail("Observation, publication and retrieval dates are not chronological.")
        if published and retrieved and published>retrieved:
            fail("Publication date cannot be later than retrieval date.")
        val = None
        if value:
            if not NUMBER.fullmatch(value):
                fail("All present values must be bounded decimal numbers.")
            val = Decimal(value)
            if (unit=="percent" and not 0<=val<=100) or (unit=="count" and val!=val.to_integral_value()) or (unit=="deg-f" and not -130<=val<=145):
                fail("Value is incompatible with the declared unit.")
        metadata=(source,label,unit,adjust)
        group = series.setdefault(key,{"metadata":metadata,"rows":{}})
        if group["metadata"]!=metadata:
            fail("One series ID has conflicting metadata.")
        cell=(val,published,retrieved,note)
        if period in group["rows"]:
            if group["rows"][period]!=cell:
                fail("A series-month has conflicting values or provenance. Resolve it before import.")
            duplicates += 1
            continue
        group["rows"][period]=cell
        skipped += val is None
    if not series or len(series)>16:
        fail("Provide one to sixteen series.")
    return series,{"input_rows":number,"duplicate_rows":duplicates,"blank_values":skipped,
                   "distinct_cells":number-duplicates, "csv_sha256":hashlib.sha256(blob).hexdigest()}


def pinned():
    out=io.StringIO(newline="")
    w=csv.writer(out,lineterminator="\n")
    w.writerow(bls_refresh.FIELDS)
    for k,x in story.source().items():
        for period,value in x["rates_pct"].items():
            w.writerow(("U.S. Bureau of Labor Statistics",x["series"],k.title()+" metro","percent",
                        "unadjusted",period,value,"",x["access_date_utc"],"Pinned LAUS official subset"))
    return out.getvalue().encode()


def snapshot(path):
    def bounded(filename, limit):
        with (path/filename).open("rb") as f:
            raw=f.read(limit+1)
        if len(raw)>limit:
            fail("Snapshot file exceeds schema cap.")
        return raw
    meta=json.loads(bounded("receipt.json", 8192))
    if meta.get("source_url")!=bls_refresh.URL:
        fail("Snapshot source is not the supported BLS endpoint.")
    raw=bounded("source.json",bls_refresh.MAX_BYTES)
    data=bounded("observations.csv",MAX_CSV)
    if (meta.get("source_sha256")!=hashlib.sha256(raw).hexdigest()
        or meta.get("observations_sha256")!=hashlib.sha256(data).hexdigest()):
        fail("Snapshot digest failed; use prior data or rerun the supported acquisition.")
    group=next((g for g,series in bls_refresh.GROUPS.items() if set(series)==set(meta["series"])),None)
    if not group or bls_refresh.convert(raw,group,meta["retrieved_utc"][:10],meta["first_year"],meta["last_year"]).encode()!=data:
        fail("Normalized observations did not reproduce from the BLS response.")
    parsed=parse(data)
    if (set(parsed[0])!=set(meta["series"]) or
        any(v["metadata"][0]!="U.S. Bureau of Labor Statistics" for v in parsed[0].values())):
        fail("Snapshot series and source differ from its receipt.")
    return data,meta


def months(start,end):
    a,b = (int(q[:4])*12+int(q[5:])-1 for q in (start,end))
    if a>b or b-a>=MAX_PERIODS:
        fail("Select an ordered range of at most 120 months.")
    return [f"{n//12:04}-{n%12+1:02}" for n in range(a,b+1)]


def report(blob, source, fields, receipt=None):
    series,audit=parse(blob)
    selected = [fields["primary"] or next(iter(series))]
    if fields["comparison"]:
        selected.append(fields["comparison"])
    if len(set(selected))!=len(selected) or any(k not in series for k in selected):
        fail("Choose distinct series IDs from the selected dataset.")
    meta=[series[k]["metadata"] for k in selected]
    if len(meta)>1 and (meta[0][2:4] != meta[1][2:4] or meta[0][2]=="custom" or
        (noaa_refresh.SOURCE in (meta[0][0],meta[1][0]) and meta[0][0]!=meta[1][0])):
        fail("Comparison requires identical known units and adjustment definition.")
    if fields["chart"]=="gap" and len(selected)!=2:
        fail("Gap view requires two comparable series.")
    allperiods=sorted({p for key in selected for p in series[key]["rows"]})
    start,end = fields["start"] or allperiods[0],fields["end"] or allperiods[-1]
    if not MONTH.fullmatch(start) or not MONTH.fullmatch(end):
        fail("Enter month bounds as YYYY-MM.")
    periods=months(start,end)
    title=clean(fields["title"],120,"story title") or "A closer look at the numbers"
    note=clean(fields["annotation"],220,"annotation")
    annotate=fields["annotation_period"]
    if (note and annotate not in periods) or (not note and annotate):
        fail("Enter both an annotation and a month in the current selection.")
    notes=[(annotate,note)] if note else []
    extra=fields.get("additional_notes","")
    if len(extra)>1200:
        fail("Use up to five annotations.")
    for line in extra.splitlines():
        month,sep,text=line.partition("|")
        if not line.strip():continue
        text=clean(text,220,"additional annotation")
        if not sep or month not in periods or not text:
            fail("Write extra annotations as YYYY-MM|note within the current selection.")
        notes.append((month,text))
    if len(notes)>5:
        fail("Use up to five annotations.")
    rows=[]
    blanks=(None,"","","")
    for p in periods:
        values=[series[k]["rows"].get(p,blanks) for k in selected]
        gap=(values[1][0]-values[0][0] if len(values)==2 and all(x[0] is not None for x in values) else None)
        rows.append((p,values,gap))
    if not any(x[0] is not None for _,values,_ in rows for x in values):
        fail("This range has no reported values. Choose another date range.")
    matched=sum(v is not None for _,_,v in rows)
    return {"title":title,"note":note,"annotate":annotate,"unit":meta[0][2],"adjust":meta[0][3],
            "notes":notes,"mode":fields["chart"],"sources":meta,"ids":selected,"source":source,"rows":rows,
            "matched":matched,"audit":audit,"receipt":receipt,
            "denominator":editorial.denominator(series,selected,periods,[x[2] for x in rows])}


def value(x):
    return format(x,"f") if x is not None else "Missing"


def chart(report):
    rows,mode=report["rows"],report["mode"]
    streams=([[gap for _,_,gap in rows]] if mode=="gap" else
              [[values[i][0] for _,values,_ in rows] for i in range(len(report["ids"]))])
    points=[v for data in streams for v in data if v is not None]
    if not points:
        return "<p>There are no matched observations in this selection.</p>"
    low,high=min(points),max(points)
    if low==high:
        low-=Decimal("1")
        high+=Decimal("1")
    def x(i):
        return 55+660*i/max(1,len(rows)-1)
    def y(v):
        return 176-140*float((v-low)/(high-low))
    body=[f'<path d="M55,36 V176 H725" fill="none" stroke="#8aa092"/>']
    for tick in range(3):
        v=low+(high-low)*tick/2
        body.append(f'<text x="8" y="{y(v)+4:.1f}" font-size="11" fill="#334b40">{escape(format(v,".2f")[:17])}</text>')
    colors=("#2c7656","#943e25")
    for j,data in enumerate(streams):
        prev=None
        for i,v in enumerate(data):
            if v is None:
                prev=None
                continue
            px,py=x(i),y(v)
            if prev is not None:
                body.append(f'<path d="M{prev[0]:.1f},{prev[1]:.1f} L{px:.1f},{py:.1f}" fill="none" stroke="{colors[j]}" stroke-width="2.5"/>')
            body.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3" fill="{colors[j]}"/>')
            prev=(px,py)
    for annotated in sorted({m for m,_ in report["notes"]}):
        at=next(i for i,row in enumerate(rows) if row[0]==annotated)
        body.append(f'<path d="M{x(at):.1f},32 V176" stroke="#64541e" stroke-dasharray="4 3"/>')
    first,last=rows[0][0],rows[-1][0]
    body.append(f'<text x="55" y="201" font-size="13">{first}</text>')
    if last!=first:
        body.append(f'<text x="714" y="201" font-size="13" text-anchor="end">{last}</text>')
    labels=["Comparison minus primary"] if mode=="gap" else [x[1] for x in report["sources"]]
    legends="".join(f'<span style="border-color:{color}">{escape(label)}</span>' for color,label in zip(colors,labels))
    return ('<figure><figcaption>Monthly observations; gaps are not interpolated. Chart scale follows selected values.</figcaption>'
            '<svg viewBox="0 0 750 208" aria-hidden="true" focusable="false">'+''.join(body)
            +'</svg><div class="legend">'+legends+'</div></figure>')


def neutral(s):
    s=str(s)
    return "'"+s if s and s[0] in "=-+@" else s


def export_csv(r):
    out=io.StringIO(newline="")
    w=csv.writer(out,lineterminator="\n")
    w.writerow(("period","role","series_id","label","unit","seasonal_adjustment","value","reported",
                "published_date","retrieved_date","footnote","source","source_csv_sha256"))
    for p,values,_ in r["rows"]:
        for i,(val,publication,retrieved,note) in enumerate(values):
            source,label,unit,adj=r["sources"][i]
            w.writerow((p,("primary","comparison")[i],r["ids"][i],neutral(label),unit,adj,
              value(val) if val is not None else "",val is not None,publication,retrieved,neutral(note),neutral(source),
              r["audit"]["csv_sha256"]))
    return out.getvalue()


def page(title, body, *, interactive=False, script_name="/studio.js"):
    script = f'<script src="{script_name}" defer></script>' if interactive else ''
    csp = """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">""" if not interactive else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">{csp}
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} · M06</title><style>{CSS}</style>{script}</head><body><a class="skip" href="#main">Skip to main content</a><main id="main" tabindex="-1">{body}</main></body></html>"""


def form(has_snapshot=False, error="", fields=None, *, noaa=None, source_notices=()):
    fields=fields or {}
    selected=fields.get("mode","snapshot" if has_snapshot else "noaa" if noaa else "archive")
    def is_selected(value):
        return " selected" if selected==value else ""
    option = (f'<option value="snapshot"{is_selected("snapshot")}>Verified BLS refresh snapshot</option>' if has_snapshot else "")
    ids=""
    locations='<option value="LNS14000000">U.S. civilian unemployment rate (BLS national)</option><option value="LAUMT481242000000003">Austin MSA (BLS metros)</option><option value="LAUMT482642000000003">Houston MSA (BLS metros)</option>'
    if noaa:
        option+=f'<option value="noaa"{is_selected("noaa")}>Retained NOAA statewide temperature edition</option>'
        locations+="".join(f'<option value="{noaa_refresh.series_id(k)}">{escape(noaa_refresh.REGIONS[k][1])}</option>' for k in noaa[1]["geographies"])
        ids="<p>NOAA geographies: "+escape(", ".join(noaa_refresh.REGIONS[k][1]+" "+noaa_refresh.series_id(k) for k in noaa[1]["geographies"]))+". Choose up to two from the same NOAA edition.</p>"
    v={k:escape(fields.get(k,""),quote=True) for k in FORM|{"additional_notes"}}
    note = f'<p class="error" role="alert">{escape(error)}</p>' if error else ""
    source_status=''.join(f'<p role="status">{escape(item)}</p>' for item in source_notices if item)
    locations=f'<datalist id="series-options">{locations}</datalist>'
    return page("Data Journalism Studio",f"""
<header><p class="eyebrow">M06 / Reporting desk</p><h1>Data Journalism Studio</h1>
<p>Build a transparent story from monthly source data: compare trends, document missing observations, and annotate important months.</p><p><a href="/reopen">Reopen a saved story</a> · <a href="/sources">Inspect available source editions</a></p></header>
<form method="post" action="/story">
<h2>1 · Choose the evidence</h2>{note}{source_status}
<label for="mode">Dataset</label><select name="mode" id="mode">{option}<option value="archive"{is_selected("archive")}>Pinned BLS metro archive</option><option value="upload"{is_selected("upload")}>My authorized monthly CSV</option></select>
<label for="pick">Load a local CSV</label><input type="file" id="pick" accept=".csv,text/csv" hidden>
<p role="status" id="file-status"></p>
<label for="data">CSV text (optional if using a built-in dataset)</label>
<textarea id="data" name="data" rows="3" spellcheck="false">{v["data"]}</textarea>
<p>Max 256 KiB; UTF-8. Header: <code>{','.join(bls_refresh.FIELDS)}</code>. The refresh CLI can produce this schema.
Only use authorized data. Never paste confidential information meant to stay out of exported stories.</p>
<h2>2 · Choose months and comparison</h2>
<div class="controls">
<div><label for="primary">Primary series ID (blank: first imported)</label><input name="primary" id="primary" maxlength="64" list="series-options" value="{v["primary"]}"></div>
<div><label for="comparison">Comparison ID (optional)</label><input name="comparison" id="comparison" maxlength="64" list="series-options" value="{v["comparison"]}"></div>
<div><label for="start">First month (optional)</label><input name="start" id="start" type="month" value="{v["start"]}"></div>
<div><label for="end">Last month (optional)</label><input name="end" id="end" type="month" value="{v["end"]}"></div>
<div><label for="chart">Chart type</label><select id="chart" name="chart"><option value="levels"{" selected" if fields.get("chart")!="gap" else ""}>Series levels</option><option value="gap"{" selected" if fields.get("chart")=="gap" else ""}>Comparison minus primary</option></select></div></div>
<p>Archive: Austin LAUMT481242000000003, Houston LAUMT482642000000003. For your CSV, use exact IDs from its series_id column.
Comparison requires compatible units, climate measure, date basis and adjustment. Never combine NOAA temperatures with BLS unemployment rates.</p>{locations}{ids}
<h2>3 · Frame the story</h2>
<label for="title">Story headline (optional)</label><input id="title" name="title" maxlength="120" value="{v["title"]}">
<div class="controls"><div><label for="annotation_period">Annotation month</label><input type="month" id="annotation_period" name="annotation_period" value="{v["annotation_period"]}"></div>
<div><label for="annotation">Annotation (optional)</label><input id="annotation" name="annotation" maxlength="220" value="{v["annotation"]}"></div></div>
<label for="additional_notes">Additional annotations (one YYYY-MM|note per line)</label><textarea name="additional_notes" id="additional_notes" rows="3">{v["additional_notes"]}</textarea>
<p>Annotations are operator notes, not source facts, and appear in the exported story. Do not make causal claims from trends alone.</p>
<div class="buttons"><button name="output" value="view">Build story</button><button name="output" value="preview">Review private article preview</button><button name="output" value="html">Download story HTML</button>
<button name="output" value="csv">Download data CSV</button><button name="output" value="draft">Save source-bound draft JSON</button>
<button name="output" value="reference">Download reference manifest</button></div></form>""",interactive=True)


def render(r, standalone=False, reopen_actions="", *, preview=False):
    head=["Month"]+[s[1] for s in r["sources"]]
    if len(r["ids"])==2:
        head.append("Difference" + (" (percentage points)" if r["unit"]=="percent" else ""))
    cells=[]
    for month,values,gap in r["rows"]:
        obs=[]
        for val,published,retrieved,note in values:
            sub=" · ".join(escape(x) for x in (
                "Published "+published if published else "", "Retrieved "+retrieved if retrieved else "",note) if x)
            obs.append(f"<td>{value(val)}"+(f"<br><small>{sub}</small>" if sub else "")+"</td>")
        cells.append(f'<tr><th scope="row">{month}</th>{"".join(obs)}'+
                     (f"<td>{value(gap)}</td>" if len(values)==2 else "")+'</tr>')
    series="".join(f'<li><strong>{escape(label)}</strong> · <code>{key}</code> · {escape(source)}</li>'
                   for key,(source,label,_,_) in zip(r["ids"],r["sources"]))
    receipt=r["receipt"]
    context=""
    if receipt and receipt.get("schema")==noaa_refresh.FORMAT:
        freshness=(f'NOAA NCEI nClimDiv <a href="{noaa_refresh.CATALOG}">dataset catalog</a> · '
                   f'<a href="{escape(receipt["source_url"])}">exact archive edition</a> '
                   f'{escape(receipt["edition_date"])}; retrieved/normalized {escape(receipt["retrieved_utc"])} '
                   f'({escape(receipt["acquisition"])}). '
                   'These are statewide area-weighted monthly estimates in °F, not differences from normal, station readings, or originally published monthly vintages. '
                   f'Raw archive SHA-256: <code>{receipt["source_sha256"]}</code>.')
        observed=[(period,values,gap) for period,values,gap in r["rows"]
                  if all(x[0] is not None for x in values)]
        if observed:
            month,vals,diff=observed[-1]
            facts="; ".join(f'{escape(x[1])}: {value(v[0])} °F' for x,v in zip(r["sources"],vals))
            follow=f'. Difference (comparison minus primary): {value(diff)} °F' if diff is not None else ""
            context=f'<p><strong>Most recent matched displayed month:</strong> {month} · {facts}{follow}. This describes selected NOAA values; it does not explain causes.</p>'
    elif receipt:
        freshness=(f'Retrieved via the <a href="https://www.bls.gov/developers/api_signature.htm">BLS public API</a> '
                   f'on {escape(receipt["retrieved_utc"])}. Published dates are unavailable. '
                   f'Raw response SHA-256: <code>{receipt["source_sha256"]}</code>.')
    elif r["source"]=="Pinned BLS archive":
        freshness=f'Pin accessed {story.VINTAGE} UTC. This is the preserved archive, not a current refresh.'
    else:
        freshness="Source labels and as-of dates in this import are operator supplied and not independently verified."
    a=r["audit"]
    note="".join(f'<aside><strong>Operator note · {month}</strong><p>{escape(text)}</p></aside>' for month,text in r["notes"])
    controls=('<p><a href="#monthly-table">Jump to monthly table</a> · <a href="#sources-audit">Jump to source audit</a>'
              +(' · <a href="/sources">Inspect source editions</a> · <a href="/">Start another story</a>' if not standalone else '')+'</p>')
    rehearsal=('<aside role="status"><strong>Private article rehearsal.</strong> Review citations, coverage and annotations below. No publish or send action exists.</aside>'
               if preview else "")
    return page(r["title"],f"""
<header><p class="eyebrow">M06 / {escape(r["source"])}</p><h1>{escape(r["title"])}</h1>
<p>{r["rows"][0][0]} to {r["rows"][-1][0]} · {escape(UNITS[r["unit"]])} · {r["adjust"]}</p>{controls}</header>{rehearsal}{reopen_actions}
<section><h2>What the series show</h2>{chart(r)}{context}{note}
<p>{len(r["rows"])} calendar months shown. {str(r["matched"])+" months with both values." if len(r["ids"])==2 else "One source series selected."}
Missing observations are not zeros, annual or adjusted estimates are not silently substituted, and co-movement is not causal.</p></section>
{editorial.render_denominators(r)}
<section><h2 id="monthly-table" tabindex="-1">Source-linked data table</h2><div class="scroll" role="region" aria-label="Monthly observations (scroll for the full table)" tabindex="0">
<table><caption>Selected values with available source dates</caption><thead><tr>
{"".join(f'<th scope="col">{escape(x)}</th>' for x in head)}</tr></thead><tbody>{"".join(cells)}</tbody></table></div></section>
<section class="audit"><h2 id="sources-audit" tabindex="-1">Sources and transformation audit</h2><p>{freshness}</p>
<ul>{series}</ul><p>Input: {a["input_rows"]} rows; {a["duplicate_rows"]} exact duplicates removed; {a["blank_values"]}
explicit missing values; {a["distinct_cells"]} distinct series-month cells. Other months have no row in the source.
Differences are comparison minus primary and use matched months only; percent differences are percentage points.</p>
<p>Normalized input CSV SHA-256: <code>{a["csv_sha256"]}</code>. A retrieval date does not establish the historical release or vintage.</p></section>""")


def upload_bytes(text):
    return text.replace("\r\n","\n").replace("\r","\n").encode("utf-8")


def selected_source(mode, text, loaded, noaa=None):
    if mode=="noaa":
        if noaa is None:fail("Load the matching frozen NOAA edition with --noaa-snapshot.")
        if text.strip():fail("Do not mix a NOAA snapshot with a pasted local CSV.")
        return noaa[0],"Retained NOAA state temperature edition",noaa[1]
    if mode=="snapshot":
        if loaded is None:fail("Load the original or candidate BLS snapshot with --snapshot before reopening this draft.")
        if text.strip():fail("Do not mix a BLS snapshot with a pasted local CSV.")
        return loaded[0],"Verified BLS refresh snapshot",loaded[1]
    if mode=="archive":
        if text.strip():fail("Do not mix the pinned archive with a pasted local CSV.")
        return pinned(),"Pinned BLS archive",None
    if mode=="upload":
        return upload_bytes(text),"Operator-authorized CSV",None
    fail("Unrecognized source choice.")


def reference_manifest(r,recipe):
    csv_data=export_csv(r).encode("utf-8")
    html_data=render(r,standalone=True).encode("utf-8")
    receipt=r["receipt"] or {}
    doc={"schema":"m06-reference-manifest.1","source":{"mode":recipe["source"]["mode"],
          "csv_sha256":recipe["source"]["csv_sha256"],"upstream_sha256":recipe["source"]["upstream_sha256"],
          "retrieved_utc":recipe["source"]["retrieved_utc"],"edition_date":receipt.get("edition_date"),
          "primary_reference":receipt.get("source_url")},
          "selection":{"series_ids":r["ids"],"unit":r["unit"],"adjustment":r["adjust"],
                       "start":r["rows"][0][0],"end":r["rows"][-1][0],"matched_months":r["matched"]},
          "artifacts":{"draft_json_sha256":hashlib.sha256(saved_story.canonical(recipe)+b"\n").hexdigest(),
                       "selection_csv_sha256":hashlib.sha256(csv_data).hexdigest(),
                       "story_html_sha256":hashlib.sha256(html_data).hexdigest()},
          "scope":"Offline artifact integrity only; no signature, publication claim, or upstream verification beyond the original snapshot."}
    return saved_story.canonical(doc)+b"\n"


def source_catalog(loaded,noaa):
    values=[("Pinned BLS metro archive",pinned(),None)]
    if loaded:values.append(("Verified BLS refresh snapshot",*loaded))
    if noaa:values.append(("Retained NOAA state temperature edition",*noaa))
    rows=[]
    for source,blob,meta in values:
        series,audit=parse(blob)
        edition=(meta.get("edition_date") or meta["retrieved_utc"]) if meta else story.VINTAGE
        for key,item in series.items():
            _,label,unit,adjust=item["metadata"]
            lo,hi=min(item["rows"]),max(item["rows"])
            periods=list(months(lo,hi)) if ((int(hi[:4])-int(lo[:4]))*12+int(hi[5:])-int(lo[5:]))<MAX_PERIODS else None
            nums=sum(c[0] is not None for c in item["rows"].values())
            missing=(str(len(periods)-nums) if periods is not None else "Coverage span exceeds 120 months")
            rows.append(f'<tr><th scope="row">{escape(label)}<br><code>{escape(key)}</code></th>'
                        f'<td>{escape(source)}<br>{escape(edition)}</td><td>{escape(UNITS[unit])} · {escape(adjust)}</td>'
                        f'<td>{lo} to {hi}</td><td>{nums} present · {missing} missing</td></tr>')
    return page("Source editions",f"""<header><p class="eyebrow">M06 / Reporting desk</p><h1>Available source editions</h1>
<p>Verified local snapshots and the pinned archive only. This page does not refresh upstream data.</p>
<p><a href="/">Back to story settings</a> · <a href="/reopen">Reopen a saved story</a></p></header>
<section><h2>Choose compatible series</h2><p>Use the exact ID and its own dataset. The span covers all supplied observations, not necessarily every month.
For NOAA the date is the archive edition; for BLS it is access or retrieval time, not historical publication date.</p>
<div class="scroll" role="region" aria-label="Available series and coverage (scroll for the full table)" tabindex="0">
<table><caption>Local source coverage by series</caption><thead><tr><th scope="col">Series</th><th scope="col">Dataset and date</th>
<th scope="col">Units and adjustment</th><th scope="col">Observation months</th><th scope="col">Coverage</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div></section>""")


def compare_editions(recipe, loaded):
    if loaded is None or recipe["source"]["mode"] not in ("archive","snapshot"):
        fail("Edition comparison requires both retained BLS versions. No source is substituted.")
    selected=recipe["settings"]
    ids=[selected["primary"]]+([selected["comparison"]] if selected["comparison"] else [])
    older,oa=parse(pinned())
    newer,na=parse(loaded[0])
    for series_id in ids:
        if series_id not in older or series_id not in newer:
            fail("Both BLS editions must cover the same exact series ID; the story is unchanged.")
        a,b=older[series_id]["metadata"],newer[series_id]["metadata"]
        if a[0]!="U.S. Bureau of Labor Statistics" or b[0]!=a[0] or a[2:]!=b[2:]:
            fail("Source, unit or adjustment differ across editions; the story is unchanged.")
    rows=[]
    counts={key:0 for key in ("unchanged","value_changed","newly_reported","no_longer_reported","missing_in_both")}
    for period in months(selected["start"],selected["end"]):
        for series_id in ids:
            a,b=(g[series_id]["rows"].get(period,(None,"","","")) for g in (older,newer))
            x,y=a[0],b[0]
            state=("missing_in_both" if x is None and y is None else "newly_reported" if x is None else
                   "no_longer_reported" if y is None else "unchanged" if x==y else "value_changed")
            counts[state]+=1
            rows.append({"period":period,"series_id":series_id,"state":state,
                         "pinned_value":str(x) if x is not None else None,
                         "retained_value":str(y) if y is not None else None,
                         "difference_percentage_points":str(y-x) if x is not None and y is not None and older[series_id]["metadata"][2]=="percent" else None,
                         "source_metadata_changed":a[1:]!=b[1:] if x is not None and y is not None else None})
    return {"schema":"m06-bls-edition-comparison.1","original_recipe_sha256":recipe["recipe_sha256"],"series_ids":ids,
            "start":selected["start"],"end":selected["end"],"counts":counts,"rows":rows,
            "pinned_access_utc":story.VINTAGE,"retained_retrieved_utc":loaded[1]["retrieved_utc"],
            "pinned_csv_sha256":oa["csv_sha256"],"retained_csv_sha256":na["csv_sha256"],
            "scope":"Differences between two retained input copies, not verified historical release revisions, causal explanations or evidence of coverage outside the displayed months."}


def edition_comparison_page(d, recipe, data):
    labels={"unchanged":"Unchanged value","value_changed":"Value changed","newly_reported":"Only in retained",
            "no_longer_reported":"Only in pinned","missing_in_both":"Not reported in either"}
    def scalar(x):return "Not reported" if x is None else escape(str(x))
    rows="".join(f'<tr><th scope="row">{r["period"]} · {escape(r["series_id"])}</th>'
                 f'<td>{scalar(r["pinned_value"])}</td><td>{scalar(r["retained_value"])}</td>'
                 f'<td>{scalar(r["difference_percentage_points"])}</td><td>{labels[r["state"]]}</td>'
                 f'<td>{("Yes" if r["source_metadata_changed"] else "No") if r["source_metadata_changed"] is not None else "Not compared"}</td></tr>'
                 for r in d["rows"])
    totals="".join(f'<li>{label}: <strong>{d["counts"][k]}</strong></li>' for k,label in labels.items())
    return page("Compare retained BLS editions",f"""<header><p class="eyebrow">M06 / Source review</p><h1>Compare retained BLS editions</h1>
<p>{d["start"]} to {d["end"]} · same series and months as the current story; the source was not changed.</p></header>
<section><h2>What differs between these inputs?</h2><p>Pinned access {escape(d["pinned_access_utc"])} UTC; retained retrieval {escape(d["retained_retrieved_utc"])}.
Neither timestamp establishes a historical release date. Notes or retrieval metadata can differ when numbers do not.</p><ul>{totals}</ul>
<p>{escape(d["scope"])}</p><div class="scroll" role="region" aria-label="BLS shared-series edition comparison" tabindex="0"><table>
<caption>Reported values, gaps, and source metadata for the same selected months</caption><thead><tr><th scope="col">Month and series</th>
<th scope="col">Pinned</th><th scope="col">Retained</th><th scope="col">Difference (pp)</th><th scope="col">Value status</th>
<th scope="col">Metadata differs</th></tr></thead><tbody>{rows}</tbody></table></div>
<form method="post" action="/reopen"><textarea hidden name="recipe">{escape(saved_story.canonical(recipe).decode())}</textarea>
<textarea hidden name="data">{escape(data)}</textarea><input type="hidden" name="adopt_target" value="">
<div class="buttons"><button name="output" value="view">Return to unchanged story</button>
<button name="output" value="edition-json">Download evidence comparison JSON</button></div></form></section>""")


def reopened_controls(recipe, data, fresh=False, bls=False):
    recipe_txt=escape(saved_story.canonical(recipe).decode(),quote=True)
    data_txt=escape(data,quote=True)
    heading="Save or revise this source-bound story" if fresh else "Reopened source-bound draft"
    describe="These exports use your current selection. Choose a draft to reopen it later." if fresh else "The source and selected values match the saved fingerprints."
    edition=('<button name="output" value="edition">Compare retained BLS editions</button>' if bls and recipe["source"]["mode"] in ("archive","snapshot") else "")
    return f"""<section><h2>{heading}</h2><p>{describe} No server copy is kept.</p>
<form method="post" action="/reopen"><textarea hidden name="recipe">{recipe_txt}</textarea><textarea hidden name="data">{data_txt}</textarea>
<input type="hidden" name="adopt_target" value=""><div class="buttons">
<button name="output" value="preview">Review private article preview</button><button name="output" value="html">Download matching HTML</button><button name="output" value="csv">Download matching data CSV</button>
<button name="output" value="draft">Download exact draft JSON</button><button name="output" value="reference">Download reference manifest</button>
{edition}<button name="output" value="edit">Edit story settings</button></div></form></section>"""


def reopen_page(error=""):
    alert=f'<p role="alert" class="error">{escape(error)}</p>' if error else ""
    return page("Reopen a saved story",f"""<header><p class="eyebrow">M06 / Archive desk</p><h1>Reopen a saved story</h1>
<p>Drafts store source fingerprints, settings and operator notes, not data. Import the original CSV again if the draft used a local file.</p>
<p><a href="/">Back to the reporting desk</a></p></header>
<form method="post" action="/reopen">{alert}
<label for="recipe-pick">Choose a saved story JSON</label><input type="file" id="recipe-pick" accept=".json,application/json">
<p id="recipe-status" role="status"></p><label for="recipe">Saved story JSON (or paste)</label><textarea id="recipe" name="recipe" rows="4"></textarea>
<label for="reopen-data-pick">Reattach authorized CSV (only for an uploaded source)</label><input type="file" id="reopen-data-pick" accept=".csv,text/csv">
<p id="reopen-data-status" role="status"></p><label for="reopen-data">Local CSV text</label><textarea id="reopen-data" name="data" rows="3"></textarea>
<input type="hidden" name="adopt_target" value=""><button name="output" value="view">Check source and reopen</button></form>""",interactive=True,script_name="/reopen.js")


def drift_page(old, new, drift, data):
    past,now=escape(drift["baseline"]),escape(drift["candidate"])
    dates=", ".join(drift["periods_changed"]) or "None · selection rows are unchanged"
    text=escape(saved_story.canonical(old).decode(),quote=True)
    csv_text=escape(data,quote=True)
    period_count=len(drift["periods_changed"])
    times=(f'<p>Previous retrieval: {escape(old["source"]["retrieved_utc"] or "not recorded")}. '
           f'Candidate retrieval: {escape(new["source"]["retrieved_utc"] or "not recorded")}.</p>')
    return page("Source vintage changed",f"""<header><p class="eyebrow">M06 / Source integrity</p><h1>Source vintage changed</h1>
<p>The saved story is unchanged. Reattach the original file or elect to save a separate, revised draft. Story and data exports are blocked for the mismatch.</p>
<p><a href="/reopen">Choose another source</a></p></header>
<section><h2>Review the changed input</h2><p>Previous input hash: <code>{past}</code></p><p>Candidate input hash: <code>{now}</code></p>{times}
<p>Periods with a changed selected value or provenance: {period_count} · {escape(dates)}.</p>
<p>Selected series or data basis changed: {"yes" if drift["selection_changed"] else "no"}. A byte-only change still needs explicit adoption.</p>
<form method="post" action="/reopen"><textarea hidden name="recipe">{text}</textarea><textarea hidden name="data">{csv_text}</textarea>
<input type="hidden" name="adopt_target" value="{new["recipe_sha256"]}">
<button name="output" value="adopt">Save a new draft bound to this source</button></form></section>""")


class StudioHandler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.request.settimeout(8)

    def log_message(self,*_):
        pass

    def reply(self,status,body,mime="text/html; charset=utf-8",name=None):
        raw=body.encode("utf-8") if isinstance(body,str) else body
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Content-Security-Policy",POLICY)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        if name:
            self.send_header("Content-Disposition",f'attachment; filename="{name}"')
        self.end_headers()
        self.wfile.write(raw)

    def allowed(self):
        host=f"127.0.0.1:{self.server.server_port}"
        if (self.headers.get_all("Host")!=[host] or
            (self.headers.get_all("Origin") or []) not in ([],[f"http://{host}"]) or
            self.headers.get("Sec-Fetch-Site")=="cross-site"):
            self.reply(403,"Use the exact local address; cross-site requests are not accepted.")
            return False
        return True

    def do_GET(self):
        if not self.allowed():
            return
        if self.path=="/":
            self.reply(200,form(bool(self.server.snapshot),noaa=self.server.noaa,source_notices=self.server.source_notices))
        elif self.path=="/sources":
            self.reply(200,source_catalog(self.server.snapshot,self.server.noaa))
        elif self.path=="/studio.js":
            self.reply(200,JS,"text/javascript; charset=utf-8")
        elif self.path=="/reopen":
            self.reply(200,reopen_page())
        elif self.path=="/reopen.js":
            self.reply(200,(ROOT/"reopen.js").read_bytes(),"text/javascript; charset=utf-8")
        else:
            self.reply(404,"Not found.")

    def do_POST(self):
        if not self.allowed():
            return
        if self.path=="/reopen":
            self.reopen();return
        if self.path!="/story":
            self.reply(404,"Not found.")
            return
        lengths=self.headers.get_all("Content-Length") or []
        if (self.headers.get_content_type()!="application/x-www-form-urlencoded" or len(lengths)!=1
            or not re.fullmatch(r"[0-9]{1,7}",lengths[0]) or self.headers.get("Transfer-Encoding")
            or self.headers.get("Content-Encoding")):
            self.reply(415,"Expected the bounded local HTML form.")
            return
        size=int(lengths[0])
        if size>MAX_POST:
            self.reply(413,"Input exceeds the local size limit.")
            return
        current=bool(self.server.snapshot)
        try:
            raw=self.rfile.read(size)
            if len(raw)!=size:
                fail("Incomplete local request.")
            args=parse_qs(raw.decode("ascii"),keep_blank_values=True,strict_parsing=True,
                          max_num_fields=len(FORM)+1,encoding="utf-8",errors="strict")
            if set(args) not in (FORM,FORM|{"additional_notes"}) or any(len(v)!=1 for v in args.values()):
                fail("Use the fields supplied by the Studio.")
            f={k:v[0] for k,v in args.items()}
            if (f["mode"] not in ("archive","snapshot","noaa","upload") or f["chart"] not in ("levels","gap") or
                f["output"] not in ("view","preview","html","csv","draft","reference")):
                fail("Invalid data or output selection.")
            blob,source,receipt=selected_source(f["mode"],f["data"],self.server.snapshot,self.server.noaa)
            r=report(blob,source,f,receipt)
            d=saved_story.build(r,f["mode"])
            if f["output"]=="draft":
                self.reply(200,saved_story.canonical(d)+b"\n","application/json; charset=utf-8","M06-story-draft.json")
            elif f["output"]=="reference":
                self.reply(200,reference_manifest(r,d),"application/json; charset=utf-8","M06-reference.json")
            elif f["output"]=="csv":
                self.reply(200,export_csv(r),"text/csv; charset=utf-8","M06-selection.csv")
            elif f["output"]=="html":
                self.reply(200,render(r,standalone=True),name="M06-story.html")
            else:
                self.reply(200,render(r,reopen_actions=reopened_controls(d,f["data"],fresh=True,bls=self.server.comparable_bls),preview=f["output"]=="preview"))
        except (UnicodeError,csv.Error):
            self.reply(422,form(current,"Check UTF-8 encoding and CSV syntax. No uploaded data was kept.",noaa=self.server.noaa))
        except ValueError as e:
            self.reply(422,form(current,str(e) if not isinstance(e,UnicodeError) else "Invalid input.",noaa=self.server.noaa))
        except (OSError, RuntimeError):
            self.reply(500,form(current,"The local story could not complete; no data was substituted.",noaa=self.server.noaa))


    def reopen(self):
        lengths=self.headers.get_all("Content-Length") or []
        if (self.headers.get_content_type()!="application/x-www-form-urlencoded" or len(lengths)!=1
            or not re.fullmatch(r"[0-9]{1,7}",lengths[0]) or self.headers.get("Transfer-Encoding")
            or self.headers.get("Content-Encoding")):
            self.reply(415,"Expected the bounded local story form.");return
        size=int(lengths[0])
        if size>MAX_POST+3*saved_story.MAX_BYTES:
            self.reply(413,"Saved story form exceeds the local bounds.");return
        try:
            raw=self.rfile.read(size)
            if len(raw)!=size:fail("Incomplete local request.")
            p=parse_qs(raw.decode("ascii"),keep_blank_values=True,strict_parsing=True,
                       max_num_fields=4,encoding="utf-8",errors="strict")
            if set(p)!={"recipe","data","output","adopt_target"} or any(len(v)!=1 for v in p.values()):
                fail("Use the supplied saved story form.")
            f={k:v[0] for k,v in p.items()}
            if f["output"] not in ("view","preview","html","csv","adopt","edit","draft","reference","edition","edition-json"):
                fail("Unknown saved story action.")
            old=saved_story.read(f["recipe"].encode("utf-8"))
            mode=old["source"]["mode"]
            blob,source,meta=selected_source(mode,f["data"],self.server.snapshot,self.server.noaa)
            settings=saved_story.reselect(old)
            try:
                story_view=report(blob,source,settings,meta)
            except ValueError:
                if hashlib.sha256(blob).hexdigest()!=old["source"]["csv_sha256"] and blob:
                    self.reply(409,reopen_page("Source vintage or file changed and cannot reproduce the saved selection. No export or adoption was made. Reattach the original source, or build a separate new story."))
                    return
                raise
            now=saved_story.build(story_view,mode)
            status=saved_story.divergence(old,now)
            if status["source_changed"] or status["selection_changed"]:
                if f["output"]=="adopt" and f["adopt_target"]==now["recipe_sha256"]:
                    new=saved_story.build(story_view,mode,old["recipe_sha256"])
                    self.reply(200,saved_story.canonical(new)+b"\n","application/json; charset=utf-8","M06-story-new-vintage.json")
                else:
                    self.reply(409,drift_page(old,now,status,f["data"]))
                return
            if f["output"]=="adopt":fail("There is no source mismatch to adopt.")
            if f["output"]=="html":
                self.reply(200,render(story_view,standalone=True),name="M06-story.html")
            elif f["output"]=="csv":
                self.reply(200,export_csv(story_view),"text/csv; charset=utf-8","M06-selection.csv")
            elif f["output"]=="draft":
                self.reply(200,saved_story.canonical(old)+b"\n","application/json; charset=utf-8","M06-story-draft.json")
            elif f["output"]=="reference":
                self.reply(200,reference_manifest(story_view,old),"application/json; charset=utf-8","M06-reference.json")
            elif f["output"] in ("edition","edition-json"):
                compared=compare_editions(old,self.server.snapshot)
                if f["output"]=="edition-json":
                    self.reply(200,saved_story.canonical(compared)+b"\n","application/json; charset=utf-8","M06-BLS-edition-comparison.json")
                else:
                    self.reply(200,edition_comparison_page(compared,old,f["data"]))
            elif f["output"]=="edit":
                self.reply(200,form(bool(self.server.snapshot),fields=settings|{"mode":mode,"data":f["data"]},noaa=self.server.noaa))
            else:
                self.reply(200,render(story_view,reopen_actions=reopened_controls(old,f["data"],bls=self.server.comparable_bls),preview=f["output"]=="preview"))
        except (UnicodeError,csv.Error,TypeError,KeyError):
            self.reply(422,reopen_page("Invalid saved story or local data. Nothing was stored."))
        except ValueError as e:
            self.reply(422,reopen_page(str(e) if not isinstance(e,json.JSONDecodeError) else "Invalid local JSON."))
        except (OSError,RuntimeError):
            self.reply(500,reopen_page("Local reopen did not complete. Nothing was written."))


def server(port, loaded=None,noaa=None,source_notices=()):
    s=HTTPServer(("127.0.0.1",port),StudioHandler)
    s.snapshot=loaded
    s.comparable_bls=bool(loaded and set(loaded[1]["series"])==set(bls_refresh.GROUPS["texas-metros"]))
    s.noaa=noaa
    s.source_notices=tuple(source_notices)
    return s


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",type=int,default=0)
    p.add_argument("--snapshot",type=Path,help="Verified BLS snapshot directory emitted by the refresh CLI")
    p.add_argument("--noaa-snapshot",type=Path,help="Retained verified NOAA nClimDiv edition directory")
    p.add_argument("--bls-candidate",type=Path,help="Try a separate same-scope BLS snapshot without overwriting the last good one")
    p.add_argument("--noaa-candidate",type=Path,help="Try a separate same-scope NOAA snapshot without overwriting the last good one")
    a=p.parse_args()
    try:
        if not 0<=a.port<=65535:
            fail("Port must be 0 to 65535.")
        baseline=snapshot(a.snapshot) if a.snapshot else editorial.expected_baseline(snapshot,ROOT)
        frozen=noaa_refresh.snapshot(a.noaa_snapshot) if a.noaa_snapshot else editorial.bundled_noaa(ROOT)
        loaded,bnotice=editorial.activate_candidate(baseline,a.bls_candidate,snapshot,'BLS')
        frozen,nnotice=editorial.activate_candidate(frozen,a.noaa_candidate,noaa_refresh.snapshot,'NOAA')
        with server(a.port,loaded,frozen,(bnotice,nnotice)) as srv:
            print(f"Open http://127.0.0.1:{srv.server_port}/ (Ctrl+C stops)",flush=True)
            try:
                srv.serve_forever()
            except KeyboardInterrupt:
                pass
    except (OSError, ValueError, KeyError, TypeError) as e:
        p.exit(2, "M06 could not start from the selected snapshot; verify its local receipt and files.\n")


if __name__=="__main__":
    main()
