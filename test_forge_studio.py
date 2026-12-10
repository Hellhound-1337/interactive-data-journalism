import http.client
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.parse import urlencode

import bls_refresh
import studio

BASE = {
    "mode":"upload", "data":"", "primary":"one", "comparison":"two","start":"2024-01","end":"2024-04",
    "chart":"gap","title":"Fixture headline","annotation_period":"","annotation":"","output":"view",
}
HEADER = ",".join(bls_refresh.FIELDS)+"\n"
DATA = HEADER+"""Fictional,one,One,percent,unadjusted,2024-01,2,,2024-06-03,
Fictional,one,One,percent,unadjusted,2024-02,,,2024-06-03,reported missing
Fictional,one,One,percent,unadjusted,2024-03,4,2024-04-01,2024-06-03,
Fictional,two,Two,percent,unadjusted,2024-01,3,,2024-06-03,
Fictional,two,Two,percent,unadjusted,2024-02,9,,2024-06-03,
Fictional,two,Two,percent,unadjusted,2024-04,0,,2024-06-03,
"""


def get(data=DATA, **kwargs):
    return studio.report(data.encode(),"Synthetic", {**BASE,**kwargs})


class StudioTests(unittest.TestCase):
    def test_monthly_oracle(self):
        r=get()
        self.assertEqual(r["matched"],1)
        self.assertEqual([studio.value(x[2]) for x in r["rows"]],["1","Missing","Missing","Missing"])
        self.assertEqual(studio.value(r["rows"][-1][1][1][0]),"0")
        self.assertEqual(r["audit"]["blank_values"],1)

    def test_duplicate_and_conflict(self):
        row=DATA.splitlines()[-1]+"\n"
        self.assertEqual(get(DATA+row)["audit"]["duplicate_rows"],1)
        with self.assertRaisesRegex(ValueError,"conflicting values"):
            get(DATA+row.replace(",0,",",1,"))

    def test_mixed_units_and_adjustments_rejected(self):
        for replacement in ("percent,seasonally-adjusted","count,unadjusted"):
            with self.assertRaisesRegex(ValueError,"identical known units"):
                get(DATA.replace("two,Two,percent,unadjusted","two,Two,"+replacement))

    def test_unsafe_labels_and_escaping(self):
        r=get(DATA.replace("two,Two,","two,=SUM,"),
              title="<not-markup>",annotation_period="2024-01",annotation="<operator note>")
        self.assertIn("&lt;not-markup&gt;",studio.render(r,standalone=True))
        self.assertIn("&lt;operator note&gt;",studio.render(r,standalone=True))
        self.assertIn("'=SUM",studio.export_csv(r))
        self.assertNotIn("<script",studio.render(r,standalone=True))

    def test_pinned_archive_is_unchanged(self):
        r=studio.report(studio.pinned(),"Pinned BLS archive",
          {**BASE,"primary":"LAUMT481242000000003","comparison":"LAUMT482642000000003","start":"","end":""})
        self.assertEqual(r["matched"],9)
        self.assertIn("not a current refresh",studio.render(r))

    def test_published_not_retrieval(self):
        with self.assertRaisesRegex(ValueError,"Publication date"):
            get(DATA.replace("2024-04-01,2024-06-03","2024-07-01,2024-06-03"))
        with self.assertRaisesRegex(ValueError,"120 months"):
            get(start="1995-01")

    def test_bls_parser_and_no_annual_conversion(self):
        k="LNS14000000"
        raw=json.dumps({"status":"REQUEST_SUCCEEDED","Results":{"series":[{"seriesID":k,"data":[
            {"period":"M02","year":"2024","value":"4.01","footnotes":[{"text":"Preliminary."}]},
            {"period":"M13","year":"2024","value":"99.9"},
        ]}]}}).encode()
        data=bls_refresh.convert(raw,"national","2024-06-03",2024,2024)
        self.assertEqual(len(data.splitlines()),2)
        self.assertIn("2024-02,4.01,,2024-06-03,Preliminary.",data)
        self.assertNotIn("99.9",data)
        with self.assertRaises(ValueError):
            bls_refresh.convert(raw,"texas-metros","2024-06-03",2024,2024)

    def test_snapshot_wrong_digest(self):
        with TemporaryDirectory() as d:
            p=Path(d)
            (p/"receipt.json").write_text(json.dumps({"source_url":bls_refresh.URL,
                "source_sha256":"bad","observations_sha256":"bad"}))
            (p/"source.json").write_text("{}")
            (p/"observations.csv").write_text(DATA)
            with self.assertRaisesRegex(ValueError,"digest"):
                studio.snapshot(p)


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.s=studio.server(0)
        self.worker=Thread(target=self.s.serve_forever,daemon=True)
        self.worker.start()

    def tearDown(self):
        self.s.shutdown()
        self.s.server_close()
        self.worker.join(2)

    def request(self, fields=None, headers=None):
        con=http.client.HTTPConnection("127.0.0.1",self.s.server_port,timeout=3)
        if fields is None:
            con.request("GET","/",headers=headers or {})
        else:
            con.request("POST","/story",urlencode(fields),{"Content-Type":"application/x-www-form-urlencoded",**(headers or {})})
        r=con.getresponse()
        result=r.status,dict(r.getheaders()),r.read().decode()
        con.close()
        return result

    def test_form_import_export_guards(self):
        self.assertIn("Data Journalism Studio",self.request()[2])
        fields={**BASE,"data":DATA}
        s,h,html=self.request(fields)
        self.assertEqual(s,200)
        self.assertIn("1 months with both values",html)
        self.assertEqual(h["Cache-Control"],"no-store")
        s,h,html=self.request({**fields,"output":"html"})
        self.assertEqual(s,200)
        self.assertIn("attachment",h["Content-Disposition"])
        self.assertNotIn('href="/"',html)
        s,h,text=self.request({**fields,"output":"csv"})
        self.assertEqual(s,200)
        self.assertEqual(len(list(studio.csv.reader(io.StringIO(text)))),9)
        self.assertEqual(self.request(fields,{"Origin":"https://external.invalid"})[0],403)
        self.assertEqual(self.request({**fields,"mode":"snapshot"})[0],422)
        result=self.request({**fields,"data":"private invalid data"})
        self.assertNotIn("private invalid data",result[2])


if __name__=="__main__":
    unittest.main()
