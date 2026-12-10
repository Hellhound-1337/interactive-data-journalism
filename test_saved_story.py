"""Exact export reconciliation and fail-closed M06 vintage protection."""
from hashlib import sha256
import http.client
import json
from html.parser import HTMLParser
from threading import Thread
import unittest
from urllib.parse import urlencode

import saved_story
import studio
from test_forge_studio import BASE, DATA

FIELDS=BASE | {"data":DATA, "annotation_period":"2024-01","annotation":"Baseline note",
               "additional_notes":"2024-03|Independent note\n2024-04|<source coverage>","output":"draft"}


class InputRead(HTMLParser):
    binding=None
    def handle_starttag(self, tag, attrs):
        kv=dict(attrs)
        if tag=="input" and kv.get("name")=="adopt_target" and kv.get("value"):
            self.binding=kv["value"]


class SavedStory(unittest.TestCase):
    def setUp(self):
        self.s=studio.server(0)
        self.t=Thread(target=self.s.serve_forever,daemon=True)
        self.t.start()
    def tearDown(self):
        self.s.shutdown();self.s.server_close();self.t.join(2)
    def call(self,path,fields=None,headers=None):
        c=http.client.HTTPConnection("127.0.0.1",self.s.server_port,timeout=4)
        try:
            h={"Content-Type":"application/x-www-form-urlencoded","Origin":f"http://127.0.0.1:{self.s.server_port}"}
            c.request("GET" if fields is None else "POST",path,None if fields is None else urlencode(fields),h|(headers or {}))
            r=c.getresponse();return r.status,dict(r.getheaders()),r.read()
        finally:c.close()
    def saved(self,**patch):
        s,h,r=self.call("/story",FIELDS|patch)
        self.assertEqual(s,200,h)
        self.assertIn("attachment",h["Content-Disposition"])
        return r
    def reopen(self,draft,data=DATA,output="view",adopt_target=""):
        return self.call("/reopen",{"recipe":draft.decode(),"data":data,"output":output,"adopt_target":adopt_target})

    def test_saved_recipe_and_same_source_exports_reproduce_exactly(self):
        self.assertIn(b"Reopen a saved story",self.call("/reopen")[2])
        b=self.saved();doc=saved_story.read(b)
        self.assertEqual(doc["source"]["csv_sha256"],sha256(DATA.encode()).hexdigest())
        self.assertEqual(len(doc["settings"]["annotations"]),3)
        self.assertNotIn(b"reported missing",b) # no observation data or source cell notes
        self.assertEqual(b,self.saved())
        status,headers,reopened=self.reopen(b)
        self.assertEqual(status,200)
        self.assertIn(b"Reopened source-bound draft",reopened)
        self.assertIn(b"Independent note",reopened)
        self.assertIn(b"&lt;source coverage&gt;",reopened)
        self.assertNotIn(b"<source coverage>",reopened)
        for fmt in ("html","csv"):
            self.assertEqual(self.call("/story",FIELDS|{"output":fmt})[2],self.reopen(b,output=fmt)[2])
        self.assertIn(b'2024-03|Independent note',self.reopen(b,output="edit")[2])

    def test_valid_revision_no_silent_retarget_and_explicit_adoption(self):
        recipe=self.saved();original=json.loads(recipe)
        revised=DATA.replace(",2024-01,3,",",2024-01,6,")
        statuses=[]
        for action in ("view","html","csv"):
            code,headers,response=self.reopen(recipe,revised,action)
            statuses.append(code)
            self.assertIn(b"Source vintage changed",response)
            self.assertIn(b"2024-01",response)
            self.assertNotIn("Content-Disposition",headers)
        self.assertEqual(statuses,[409,409,409])
        html=InputRead();html.feed(response.decode())
        self.assertTrue(html.binding)
        self.assertEqual(self.reopen(recipe,revised,"adopt","0"*64)[0],409)
        code,headers,new=self.reopen(recipe,revised,"adopt",html.binding)
        self.assertEqual(code,200)
        self.assertIn("new-vintage",headers["Content-Disposition"])
        newer=saved_story.read(new)
        self.assertEqual(newer["previous_recipe_sha256"],original["recipe_sha256"])
        self.assertNotEqual(newer["source"],original["source"])
        self.assertEqual(newer["settings"],original["settings"])
        self.assertEqual(self.reopen(recipe)[0],200)
        self.assertEqual(self.reopen(new,revised)[0],200)
        self.assertEqual(self.reopen(new,DATA)[0],409)

    def test_byte_change_and_missing_series_report_changed_without_overwrite(self):
        old=self.saved()
        status,h,b=self.reopen(old,DATA.replace("\n","\r\n"))
        self.assertEqual(status,200) # line endings normalized at browser ingress
        byte_only=DATA.replace(",2024-01,2,",",2024-01,2.0,",1)
        status,h,b=self.reopen(old,byte_only)
        self.assertEqual(status,409)
        self.assertIn(b"selection rows are unchanged",b)
        missing="\n".join(x for x in DATA.splitlines() if ",two,Two," not in x)+"\n"
        status,h,b=self.reopen(old,missing)
        self.assertEqual(status,409)
        self.assertIn(b"cannot reproduce the saved selection",b)

    def test_archive_no_csv_or_upload_not_auto_substituted(self):
        old=self.saved(mode="archive",data="",primary="LAUMT481242000000003",comparison="LAUMT482642000000003",
                       start="",end="",annotation_period="",annotation="",additional_notes="")
        self.assertEqual(self.reopen(old,"")[0],200)
        self.assertEqual(self.reopen(old,DATA)[0],422)
        self.assertEqual(self.reopen(self.saved(),"")[0],422)

    def test_untrusted_recipe_input_origin_and_annotations(self):
        recipe=self.saved()
        for fake in (recipe.replace(b"Baseline note",b"Changed text"),recipe.replace(b'"mode":"upload"',b'"mode":[]'),
                     b'{"schema":"bad","schema":"conflict"}'):
            s,h,b=self.reopen(fake)
            self.assertEqual(s,422);self.assertNotIn("Content-Disposition",h)
        payload={"recipe":recipe.decode(),"data":DATA,"output":"html","adopt_target":""}
        self.assertEqual(self.call("/reopen",payload,{"Origin":"https://external.invalid"})[0],403)
        self.assertEqual(self.call("/story",FIELDS|{"additional_notes":"2024-09|Outside range"})[0],422)
