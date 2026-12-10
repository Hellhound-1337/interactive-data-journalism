"""Optional read-only acquisition of documented monthly BLS data; no key or retry."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import urllib.request
from urllib.error import HTTPError, URLError

URL = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
GROUPS = {"texas-metros": {"LAUMT481242000000003": "Austin metro",
                           "LAUMT482642000000003": "Houston metro"},
          "national": {"LNS14000000": "US civilian unemployment rate"}}
FIELDS = ("source","series_id","series_label","unit","adjustment","period","value",
          "published_date","retrieved_date","note")
MAX_BYTES = 262144


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def convert(raw, group, retrieved, first, last):
    if len(raw) > MAX_BYTES:
        raise ValueError("BLS reply exceeds limit.")
    d = json.loads(raw)
    if d.get("status") != "REQUEST_SUCCEEDED" or not isinstance(d.get("Results", {}).get("series"), list):
        raise ValueError("BLS API did not report a successful series result.")
    units = "percent"
    adj = "unadjusted" if group == "texas-metros" else "seasonally-adjusted"
    requested = GROUPS[group]
    found, rows = set(), []
    for series in d["Results"]["series"]:
        key = series["seriesID"]
        if key not in requested or key in found or not series["data"]:
            raise ValueError("Invalid, unexpected or empty BLS series.")
        found.add(key)
        periods = set()
        for row in series["data"]:
            month, year = row["period"], row["year"]
            value = row["value"]
            if not isinstance(month,str) or not isinstance(year,str) or not re.fullmatch(r"\d{4}",year):
                raise ValueError("Invalid BLS period or year.")
            if month == "M13":
                continue  # BLS annual-average entry, not a month.
            if (not re.fullmatch(r"M(?:0[1-9]|1[0-2])", month) or not first<=int(year)<=last
                or not isinstance(value,str) or (value != "-" and
                    (not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,6})?",value) or not 0<=float(value)<=100))):
                raise ValueError("Unexpected BLS month, year or rate.")
            period = f"{year}-{month[1:]}"
            if period in periods or period > retrieved[:7]:
                raise ValueError("Repeated or future BLS monthly period.")
            periods.add(period)
            notes = []
            for x in row.get("footnotes", []):
                if not isinstance(x,dict):
                    raise ValueError("Malformed BLS footnote.")
                if x.get("text"):
                    notes.append(str(x["text"])[:160])
            rows.append(("U.S. Bureau of Labor Statistics", key, requested[key], units, adj,
                         period, "" if value == "-" else value, "", retrieved, "; ".join(notes)[:160]))
        if not periods:
            raise ValueError("BLS returned no monthly periods.")
    if found != set(requested):
        raise ValueError("A requested BLS series did not arrive; no snapshot was written.")
    out = io.StringIO(newline="")
    w = csv.writer(out,lineterminator="\n")
    w.writerow(FIELDS)
    w.writerows(sorted(rows,key=lambda x:(x[1],x[5])))
    return out.getvalue()


def fetch(group, first, last):
    body = json.dumps({"seriesid":list(GROUPS[group]), "startyear":str(first), "endyear":str(last)}).encode()
    req = urllib.request.Request(URL, data=body, headers={"Content-Type":"application/json",
                                 "Accept":"application/json","User-Agent":"M06-Data-Journalism/0.2"}, method="POST")
    with urllib.request.build_opener(NoRedirect).open(req,timeout=8) as response:
        if response.status!=200 or response.headers.get_content_type()!="application/json":
            raise ValueError("BLS did not return a successful JSON reply.")
        raw = response.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:
        raise ValueError("BLS reply exceeds limit.")
    return raw


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--series",choices=GROUPS,required=True)
    p.add_argument("--first-year",type=int,required=True)
    p.add_argument("--last-year",type=int,required=True)
    p.add_argument("--directory",type=Path,required=True,help="Existing directory for uniquely timestamped snapshots")
    a=p.parse_args(argv)
    try:
        now = datetime.now(timezone.utc)
        if not 1990<=a.first_year<=a.last_year<=now.year or a.last_year-a.first_year>2:
            raise ValueError("Specify at most three calendar years within 1990 through this year.")
        if not a.directory.is_dir():
            raise ValueError("Choose an existing output directory.")
        raw=fetch(a.series,a.first_year,a.last_year)
        csv_text=convert(raw,a.series,now.date().isoformat(),a.first_year,a.last_year)
        stem=f"{a.series}-{now:%Y%m%dT%H%M%S%fZ}"
        # A new snapshot directory is never used as the latest pointer. Failed
        # pulls and failed validation cannot overwrite the pinned archive or
        # any prior snapshot. Only emit the CSV path after its receipt exists.
        dest=a.directory/stem
        dest.mkdir(mode=0o700,exist_ok=False)
        (dest/"source.json").write_bytes(raw)
        (dest/"observations.csv").write_text(csv_text,encoding="utf-8")
        (dest/"receipt.json").write_text(json.dumps({"source_url":URL,
            "method":"documented read-only POST", "series":list(GROUPS[a.series]), "retrieved_utc":now.isoformat(),
            "first_year":a.first_year, "last_year":a.last_year, "source_sha256":hashlib.sha256(raw).hexdigest(),
            "observations_sha256":hashlib.sha256(csv_text.encode()).hexdigest(),
            "publication_time":"unavailable; retrieval is not original publication",
            "rights":"U.S. BLS data, cite BLS; https://www.bls.gov/opub/copyright-information.htm"},indent=2)+"\n",encoding="utf-8")
        print(dest/"observations.csv")
    except HTTPError as e:
        p.exit(2,f"BLS returned HTTP {e.code}; no retry or snapshot. The existing archive is untouched.\n")
    except (URLError, OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        p.exit(2,f"No refresh snapshot completed ({type(e).__name__}). Existing snapshots are unchanged.\n")


if __name__=="__main__":
    main()
