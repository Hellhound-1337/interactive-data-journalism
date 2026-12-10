import csv
from contextlib import closing
import http.client
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.parse import urlencode

import noaa_refresh as noaa
import saved_story
import studio


def line(code, values, year=2025):
    return code+"002"+str(year)+"".join(f"{v:>7}" for v in values)+"   "


# Synthetic parser fixture only. Actual NOAA verification uses retained edition
# bytes separately and no external request in this suite.
COLORADO=["35.30"]*11+["-99.99"]
TEXAS=["53.80"]*12
OFFSET="header from non-target  ".encode("ascii","replace").decode("ascii")
RAW=("\n".join((OFFSET,line("005",COLORADO),line("041",TEXAS)))+"\n").encode()
FIX={"mode":"noaa","data":"","primary":noaa.series_id("colorado"),"comparison":noaa.series_id("texas"),
     "start":"2025-01","end":"2025-12","chart":"gap","title":"Illustrative NOAA-layout temperatures",
     "annotation_period":"2025-06","annotation":"Synthetic test note","output":"view"}
META={"schema":noaa.FORMAT,"source":noaa.SOURCE,"edition_slug":"20251105","edition_date":"2025-11-05",
    "source_url":"https://"+noaa.HOST+noaa.path("20251105"),"retrieved_utc":"2025-12-08T00:00:00+00:00",
    "geographies":["colorado","texas"],"series":[noaa.series_id("colorado"),noaa.series_id("texas")],
    "first_year":2025,"last_year":2025,"acquisition":"synthetic local response fixture"}
# A complete historical edition follows December; use January 2026 for the selected test year.
META.update(edition_slug="20260105",edition_date="2026-01-05",retrieved_utc="2026-01-06T00:00:00+00:00",
            source_url="https://"+noaa.HOST+noaa.path("20260105"))


def normalized():
    return noaa.convert(RAW,META["geographies"],2025,2025,META["edition_slug"],META["retrieved_utc"][:10])


def prepare(root):
    d=normalized()
    m={**META,"source_sha256":noaa.sha(RAW),"observations_sha256":noaa.sha(d)}
    (root/"source.txt").write_bytes(RAW)
    (root/"observations.csv").write_bytes(d)
    (root/"receipt.json").write_text(json.dumps(m))
    return d,m


class NOAAData(unittest.TestCase):
    def test_noaa_projection_and_exact_labeled_values(self):
        rows=list(csv.DictReader(io.StringIO(normalized().decode())))
        self.assertEqual(len(rows),24)
        self.assertTrue(all(x["unit"]=="deg-f" and x["published_date"]=="" for x in rows))
        self.assertEqual(rows[11]["value"],"")
        self.assertEqual(rows[-1]["value"],"53.80")
        self.assertIn("edition",rows[-1]["note"])

    def test_malformed_selected_rows_and_duplicates_fail_closed(self):
        for raw in (RAW.replace(b"0410022025",b"0410032025"),
                    RAW.replace(b"53.80",b"38",1),RAW+b"\n"+line("005",COLORADO).encode()):
            with self.subTest(raw=raw[-24:]), self.assertRaises(ValueError):
                noaa.convert(raw,META["geographies"],2025,2025,META["edition_slug"],META["retrieved_utc"][:10])

    def test_snapshot_hash_and_incompatible_series(self):
        with TemporaryDirectory() as d:
            p=Path(d)
            values,meta=prepare(p)
            self.assertEqual(noaa.snapshot(p),(values,meta))
            (p/"observations.csv").write_bytes(values.replace(b"53.80",b"54.80"))
            with self.assertRaises(ValueError):
                noaa.snapshot(p)
        mixed=normalized()+b"U.S. Bureau of Labor Statistics,AUSTIN,Metro rate,percent,unadjusted,2025-01,4,,2026-01-06,\n"
        with self.assertRaisesRegex(ValueError,"identical known units"):
            studio.report(mixed,"synthetic",{**FIX,"comparison":"AUSTIN"})

    def test_cited_gap_uses_matching_month_and_missing_not_zero(self):
        with TemporaryDirectory() as d:
            values,meta=prepare(Path(d))
            r=studio.report(values,"Prototype NOAA schema",FIX,meta)
            self.assertEqual(r["matched"],11)
            self.assertIsNone(r["rows"][-1][2])
            self.assertIn("2025-11",studio.render(r))
            self.assertIn("18.50 °F",studio.render(r))
            self.assertIn("2026-01-05",studio.render(r))
            self.assertEqual(saved_story.read(saved_story.canonical(saved_story.build(r,"noaa")))["source"]["mode"],"noaa")


class LocalStory(unittest.TestCase):
    def test_noaa_in_primary_studio_reopen_and_matching_exports(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            prepare(root)
            with studio.server(0,noaa=noaa.snapshot(root)) as srv:
                t=Thread(target=srv.serve_forever,daemon=True)
                t.start()
                def go(path,args=None):
                    with closing(http.client.HTTPConnection("127.0.0.1",srv.server_port,timeout=4)) as con:
                        if args is None:con.request("GET",path)
                        else:con.request("POST",path,urlencode(args),{"Content-Type":"application/x-www-form-urlencoded"})
                        r=con.getresponse();return r.status,dict(r.getheaders()),r.read()
                try:
                    self.assertIn(b"Retained NOAA statewide temperature",go("/")[2])
                    draft=go("/story",{**FIX,"output":"draft"})[2].decode()
                    self.assertIn(b"source and selected values match",go("/reopen",{"recipe":draft,"data":"","output":"view","adopt_target":""})[2])
                    for output in ("html","csv"):
                        orig=go("/story",{**FIX,"output":output})
                        replay=go("/reopen",{"recipe":draft,"data":"","output":output,"adopt_target":""})
                        self.assertEqual(orig[0],200)
                        self.assertEqual(orig[2],replay[2])
                    polluted=go("/story",{**FIX,"data":"junk","output":"view"})
                    self.assertEqual(polluted[0],422)
                    self.assertNotIn(b"junk",polluted[2])
                finally:
                    srv.shutdown()
                    t.join(3)
