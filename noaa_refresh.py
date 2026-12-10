"""Refresh a bounded, exact NOAA nClimDiv state-average-temperature archival edition."""
import argparse
import csv
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import http.client
import io
import json
from pathlib import Path
import re

from bls_refresh import FIELDS

HOST="www.ncei.noaa.gov"
BASE="/monitoring-content/data/us/climdiv/monthly/current/"
DOCS="https://www.ncei.noaa.gov/monitoring-content/data/us/climdiv/monthly/current/state-readme.txt"
CATALOG="https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc%3AC00005"
RIGHTS="https://www.ncei.noaa.gov/sites/default/files/2023-12/NCEI%20PD-10-2-02%20-%20Open%20Data%20Policy%20Signed.pdf"
SOURCE="NOAA NCEI nClimDiv"
MEASURE="Statewide monthly mean temperature"
FORMAT="noaa-nclimdiv-state-average-temperature-v1"
REGIONS={"texas":("041","Texas"),"oklahoma":("034","Oklahoma"),"colorado":("005","Colorado")}
MAX_RAW=1_500_000
MAX_CSV=256*1024


def sha(data):
    return hashlib.sha256(data).hexdigest()


def edition(value):
    if not re.fullmatch(r"[0-9]{8}",value):
        raise ValueError("Use a documented nClimDiv edition YYYYMMDD.")
    d=datetime.strptime(value,"%Y%m%d").date()
    if not 2000<=d.year or d>datetime.now(timezone.utc).date():
        raise ValueError("Invalid or future NOAA archive edition.")
    return d


def path(value):
    edition(value)
    return BASE+"climdiv-tmpcst-v1.0.0-"+value


def series_id(key):
    return "CLIMDIV-"+REGIONS[key][0]+"-TAVG"


def convert(raw,groups,first,last,archive,retrieved):
    ed=edition(archive)
    fetched=date.fromisoformat(retrieved)
    if (not 0<len(raw)<=MAX_RAW or not isinstance(groups,(list,tuple)) or not 1<=len(groups)<=3
        or len(set(groups))!=len(groups) or any(k not in REGIONS for k in groups)
        or type(first) is not int or type(last) is not int
        or not 1900<=first<=last<=ed.year or last-first>=9 or ed>fetched):
        raise ValueError("Unsupported geography, period, vintage or data size.")
    selection={REGIONS[k][0]:k for k in groups}
    seen=set()
    rows=[]
    for line in raw.decode("ascii").splitlines():
        key=selection.get(line[:3])
        if not key:
            continue
        if not line[:10].isdigit() or line[3:6]!="002":
            raise ValueError("Unexpected nClimDiv state/element identity for a selected geography.")
        y=int(line[6:10])
        if not first<=y<=last:
            continue
        if len(line.rstrip(" "))!=94:
            raise ValueError("Selected NOAA state/year row did not have the documented width.")
        if (key,y) in seen:
            raise ValueError("Duplicate region and year in the NOAA edition.")
        seen.add((key,y))
        for month in range(1,13):
            s=line[10+(month-1)*7:10+month*7].strip()
            observed=f"{y:04d}-{month:02d}"
            if not re.fullmatch(r"-?[0-9]{1,3}\.[0-9]{1,2}",s):
                raise ValueError("Unexpected NOAA temperature cell format.")
            value=Decimal(s)
            missing=value==Decimal("-99.99")
            if missing and observed>ed.isoformat()[:7]:
                continue
            if not missing and (not -80<=value<=130 or observed>ed.isoformat()[:7]):
                raise ValueError("Temperature or period is inconsistent with the selected edition.")
            code,region=REGIONS[key]
            note=f"NOAA nClimDiv {ed.isoformat()} edition · statewide code {code}; monthly originals not timestamped"
            rows.append((SOURCE,series_id(key),region+" statewide average temperature","deg-f",
                         "not-applicable",observed,"" if missing else str(value),"",retrieved,note))
    if len(seen)!=len(groups)*(last-first+1):
        raise ValueError("NOAA snapshot omitted one of the selected state-year records.")
    out=io.StringIO(newline="")
    w=csv.writer(out,lineterminator="\n")
    w.writerow(FIELDS)
    w.writerows(sorted(rows,key=lambda x:(x[1],x[5])))
    return out.getvalue().encode()


def fetch(archive):
    c=http.client.HTTPSConnection(HOST,timeout=12)
    try:
        c.request("GET",path(archive),headers={"Accept":"text/plain, application/octet-stream","User-Agent":"M06 historical nClimDiv metadata /0.3"})
        r=c.getresponse()
        if r.status!=200:
            raise ValueError(f"NOAA archive HTTP {r.status}; no retry or redirect.")
        kind=r.getheader("Content-Type","").split(";",1)[0].strip().lower()
        # The agency serves this exact fixed-width artifact without a MIME
        # header. Permit that documented byte file only with a valid bounded
        # Content-Length; projectors still require strict ASCII/numeric rows.
        expected=r.getheader("Content-Length","")
        if kind not in ("text/plain","application/octet-stream","application/x-download","") or (not kind and not (
            expected.isascii() and expected.isdigit() and 0<int(expected)<=MAX_RAW)):
            raise ValueError("Unexpected NOAA archive media type or size.")
        raw=r.read(MAX_RAW+1)
        if len(raw)>MAX_RAW:
            raise ValueError("NOAA data exceeded the bounded archive limit.")
        return raw
    finally:
        c.close()


def snapshot(folder):
    def bounded(name,cap):
        with (folder/name).open("rb") as f:
            b=f.read(cap+1)
        if len(b)>cap:
            raise ValueError("NOAA snapshot component exceeded its size limit.")
        return b
    meta=json.loads(bounded("receipt.json",8192))
    raw,normalized=bounded("source.txt",MAX_RAW),bounded("observations.csv",MAX_CSV)
    if (meta.get("schema")!=FORMAT or meta["source_url"]!="https://"+HOST+path(meta["edition_slug"])
        or meta["source_sha256"]!=sha(raw) or meta["observations_sha256"]!=sha(normalized)
        or meta["edition_date"]!=edition(meta["edition_slug"]).isoformat()
        or meta["series"]!=[series_id(s) for s in meta["geographies"]]):
        raise ValueError("NOAA snapshot provenance or hashes differ.")
    replay=convert(raw,meta["geographies"],meta["first_year"],meta["last_year"],meta["edition_slug"],meta["retrieved_utc"][:10])
    if normalized!=replay:
        raise ValueError("NOAA normalized rows did not reproduce from the retained edition.")
    return normalized,meta


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--edition",required=True,help="Exact YYYYMMDD edition observed in NOAA's catalog")
    p.add_argument("--region",action="append",choices=REGIONS,required=True)
    p.add_argument("--first-year",type=int,required=True)
    p.add_argument("--last-year",type=int,required=True)
    p.add_argument("--directory",type=Path,required=True,help="Existing private output directory")
    p.add_argument("--retain-raw",type=Path,help="Optional new private path for exact raw bytes before projection")
    p.add_argument("--raw-replay",type=Path,help="Previously acquired authorized exact NOAA body, no network")
    a=p.parse_args()
    try:
        epoch=edition(a.edition)
        if not a.directory.is_dir() or len(set(a.region))!=len(a.region) or not 1900<=a.first_year<=a.last_year<=epoch.year or a.last_year-a.first_year>=9:
            raise ValueError("Check output directory, unique regions and a historical selection of up to nine years.")
        if a.raw_replay:
            if not a.raw_replay.is_file() or a.raw_replay.is_symlink():
                raise ValueError("Use a regular local NOAA source body for replay.")
            with a.raw_replay.open("rb") as f:
                raw=f.read(MAX_RAW+1)
        else:
            raw=fetch(a.edition)
        if a.retain_raw:
            with a.retain_raw.open("xb") as f:
                f.write(raw)
        now=datetime.now(timezone.utc)
        values=convert(raw,a.region,a.first_year,a.last_year,a.edition,now.date().isoformat())
        dest=a.directory/f"nclimdiv-{a.edition}-{now:%Y%m%dT%H%M%S%fZ}"
        dest.mkdir(mode=0o700,exist_ok=False)
        (dest/"source.txt").write_bytes(raw)
        (dest/"observations.csv").write_bytes(values)
        meta={"schema":FORMAT,"source":SOURCE,"source_url":"https://"+HOST+path(a.edition),"edition_slug":a.edition,
              "edition_date":epoch.isoformat(),"retrieved_utc":now.isoformat(),"first_year":a.first_year,"last_year":a.last_year,
              "geographies":a.region,"series":[series_id(k) for k in a.region],"source_sha256":sha(raw),
              "observations_sha256":sha(values),"units":"degrees Fahrenheit","measure":MEASURE,
              "period_note":"Month of statewide area average, not original publication date.",
              "dataset_catalog":CATALOG,"acquisition":"original HTTPS response" if not a.raw_replay else
                  "operator-provided archived source bytes; normalization time not independent ingestion proof"}
        (dest/"receipt.json").write_text(json.dumps(meta,indent=2)+"\n",encoding="utf-8")
        print(dest)
    except (KeyError,ValueError,TypeError,OSError,http.client.HTTPException) as e:
        p.exit(2,str(e)+"; no automatic fallback to BLS or synthetic data.\n")


if __name__=="__main__":
    main()
