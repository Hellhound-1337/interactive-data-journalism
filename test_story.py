import csv,hashlib,io,json,pathlib,subprocess,sys,time,unittest
from fractions import Fraction
ROOT=pathlib.Path(__file__).resolve().parent
def cli(*args):
    return subprocess.run([sys.executable,"-B","story.py",*args],cwd=ROOT,capture_output=True,timeout=5)
class TestStory(unittest.TestCase):
    def as_json(self,*args):
        v=cli("--format","json",*args);self.assertEqual(v.returncode,0,v.stderr);return json.loads(v.stdout)
    def test_every_month_against_independent_integer_tenths_and_archive(self):
        pairs=[(37,49),(37,47),(34,44),(34,43),(35,46),(41,52),(40,51),(39,50),(37,46)]
        expected=[{"period":f"2026-{i:02d}","austin_pct":f"{a//10}.{a%10}","houston_pct":f"{h//10}.{h%10}","houston_minus_austin_pp":f"+{(h-a)//10}.{(h-a)%10}"} for i,(a,h) in enumerate(pairs,1)]
        d=self.as_json()
        self.assertEqual(d["data"],expected)
        self.assertEqual(d["data"],json.loads((ROOT/"official/comparison.json").read_bytes())["data"])
        self.assertIn("9 of 9 selected months",d["observation"])
        for numerator,denominator,tenths in ((57472,1573403,37),(180137,3927670,46)):
            self.assertEqual(round(Fraction(numerator*1000,denominator)),tenths)
    def test_filters_sort_ties_exact_and_explained(self):
        d=self.as_json("--start","2026-02","--end","2026-08","--min-gap-pp","1.1","--sort","gap-desc")
        self.assertEqual([x["period"] for x in d["data"]],["2026-05","2026-06","2026-07","2026-08"])
        self.assertEqual(d["selection"],{"start":"2026-02","end":"2026-08","minimum_gap_pp":"1.1","sort":"gap-desc","matched_before_gap_filter":7,"selected":4})
        self.assertIn("4 of 4 selected months",d["observation"])
        a=self.as_json("--sort","gap-asc")["data"]
        self.assertEqual([x["period"] for x in a[:2]],["2026-04","2026-09"])
        self.assertEqual(self.as_json("--sort","month-desc")["data"][0]["period"],"2026-09")
    def test_csv_and_html_follow_same_single_month(self):
        args=("--start","2026-09","--end","2026-09")
        j=self.as_json(*args)["data"][0]
        c=cli("--format","csv",*args);self.assertEqual(c.returncode,0)
        row,=csv.DictReader(io.StringIO(c.stdout.decode()))
        self.assertEqual({k:row[k] for k in j},j)
        self.assertEqual(row["vintage_utc"],"2026-12-08");self.assertEqual(row["seasonal_adjustment"],"not seasonally adjusted")
        h=cli(*args);self.assertEqual(h.returncode,0)
        for value in (b"2026-09",b"3.7",b"4.6",b"+0.9",b"not seasonally adjusted",b"2026-12-08",b"LAUMT481242000000003",b"LAUMT482642000000003"):
            self.assertIn(value,h.stdout)
        self.assertNotIn(b">2026-08<",h.stdout);self.assertNotIn(b"<script",h.stdout)
    def test_reject_invalid_and_empty_and_recover(self):
        for args in (("--start","2026-10"),("--start","2026-09","--end","2026-01"),("--min-gap-pp","NaN"),("--min-gap-pp","2.0")):
            r=cli(*args);self.assertEqual(r.returncode,2);self.assertFalse(r.stdout)
        self.assertEqual(len(self.as_json()["data"]),9)
    def test_repeat_cli_bytes(self):
        for f in ("html","json","csv"):
            x=cli("--format",f);y=cli("--format",f)
            self.assertEqual(x.returncode,0);self.assertEqual(x.stdout,y.stdout)
if __name__=="__main__":unittest.main()
