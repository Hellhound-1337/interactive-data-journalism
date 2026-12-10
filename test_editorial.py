"""Exact denominator and original-source/rehearsal checks; no authority calls."""
from contextlib import closing
from decimal import Decimal
from pathlib import Path
import http.client
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode

import editorial
import studio
import verify_reference
from test_forge_studio import get,BASE

ROOT=Path(__file__).resolve().parent


class EditorialTests(unittest.TestCase):
    def test_disjoint_denominators_keep_reported_zero(self):
        r=get()
        self.assertEqual(r['denominator']['counts'],[(2,1,1),(3,0,1)])
        self.assertEqual(r['denominator']['mean_matched_gap'],Decimal('1.000'))
        self.assertIn('not a population-weighted',studio.render(r))
        self.assertIn('<td>0</td>',studio.render(r))

    def test_no_overlap_never_uses_single_arm_or_zero_as_pair(self):
        r=get(start='2024-03',end='2024-04')
        self.assertEqual(r['denominator']['counts'],[(1,0,1),(1,0,1)])
        self.assertIsNone(r['denominator']['mean_matched_gap'])
        self.assertIn('Mean paired gap is withheld',studio.render(r))

    def test_candidate_identity_and_prior_source_do_not_mutate(self):
        earlier=(b'a',dict(series=['one'],retrieved_utc='2026-10-15T00:00:00+00:00'))
        newer=(b'b',dict(series=['one'],retrieved_utc='2026-11-15T00:00:00+00:00'))
        diff=(b'b',dict(series=['two'],retrieved_utc='2026-11-15T00:00:00+00:00'))
        old=(b'b',dict(series=['one'],retrieved_utc='2026-09-15T00:00:00+00:00'))
        self.assertEqual(editorial.activate_candidate(earlier,'x',lambda _:newer,'BLS')[0],newer)
        for bad in [diff,old]:
            chosen,note=editorial.activate_candidate(earlier,'x',lambda _:bad,'BLS')
            self.assertIs(chosen,earlier)
            self.assertIn('Kept',note)

    def test_actual_cli_bad_candidate_retains_bundled_public_data_and_previews(self):
        with TemporaryDirectory() as tmp:
            bad=Path(tmp)/'receipt.json';bad.write_text('{"invalid":true}')
            with subprocess.Popen([sys.executable,'-B','studio.py','--port','0','--bls-candidate',tmp],
                cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) as app:
                try:
                    port=int(app.stdout.readline().split(':')[-1].split('/')[0])
                    def call(path,args=None):
                        with closing(http.client.HTTPConnection('127.0.0.1',port,timeout=4)) as conn:
                            conn.request('POST' if args else 'GET',path,urlencode(args) if args else '',{
                               'Content-Type':'application/x-www-form-urlencoded'})
                            result=conn.getresponse()
                            return result.status,dict(result.getheaders()),result.read()
                    self.assertIn(b'Kept the last verified local source',call('/')[2])
                    summary=call('/sources')[2]
                    for key in ['LNS14000000','LAUMT481242000000003','CLIMDIV-005-TAVG','CLIMDIV-041-TAVG']:
                        self.assertIn(key.encode(),summary)
                    national={**BASE,'mode':'snapshot','primary':'LNS14000000','comparison':'','chart':'levels',
                              'start':'2026-10','end':'2026-12','output':'preview'}
                    status,h,html=call('/story',national)
                    self.assertEqual(status,200);self.assertNotIn('Content-Disposition',h)
                    self.assertIn(b'Private article rehearsal',html)
                    self.assertIn(b'<td>4.0',html);self.assertIn(b'<td>Missing',html)
                    self.assertIn(b'<td>2</td><td>0</td><td>1</td>',html)
                    noaa={**BASE,'mode':'noaa','primary':'CLIMDIV-005-TAVG','comparison':'CLIMDIV-041-TAVG','chart':'gap',
                          'start':'2025-10','end':'2025-12','output':'preview'}
                    body=call('/story',noaa)[2]
                    self.assertIn(b'20.633',body)
                    self.assertIn(b'<td>3</td><td>0</td><td>0</td>',body)
                    self.assertNotIn(b'LAUMT',body)
                    for fields in (national,noaa):
                        local=[call('/story',fields|{'output':key})[2] for key in ('reference','draft','csv','html')]
                        self.assertEqual(verify_reference.replay_exact(*local)['reproduced_artifacts'],4)
                        self.assertNotIn(b'Private article rehearsal',local[-1])
                    self.assertEqual(bad.read_text(),'{"invalid":true}')
                finally:
                    app.terminate();app.wait(timeout=4)
