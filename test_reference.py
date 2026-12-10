import json
import unittest

import saved_story
import studio
import verify_reference


class ReferenceArtifacts(unittest.TestCase):
    def test_pinned_reference_is_exact_and_recomputable(self):
        data=studio.pinned()
        report=studio.report(data,'Pinned BLS archive',dict(primary="LAUMT481242000000003",
            comparison="LAUMT482642000000003",start="2026-01",end="2026-06",chart="gap",title="Metro review",
            annotation="",annotation_period=""))
        draft=saved_story.build(report,"archive")
        manifest=studio.reference_manifest(report,draft)
        artifacts=(saved_story.canonical(draft)+b'\n',studio.export_csv(report).encode(),studio.render(report,True).encode())
        verified=verify_reference.verify(manifest,*artifacts)
        self.assertTrue(verified["verified"])
        self.assertEqual(verified["calendar_months"],6)
        self.assertEqual(verified["latest_matched_difference"]["month"],"2026-06")
        for i in range(len(artifacts)):
            altered=list(artifacts);altered[i]+=b' '
            with self.assertRaises(ValueError):verify_reference.verify(manifest,*altered)
        self.assertIsNone(json.loads(manifest)['source']['upstream_sha256'])

    def test_source_replay_detects_rehashed_article_and_manifest_fields(self):
        from hashlib import sha256
        report=studio.report(studio.pinned(),"Pinned BLS archive",dict(primary="LAUMT481242000000003",
            comparison="",start="2026-01",end="2026-02",chart="levels",title="Metro review",
            annotation="",annotation_period=""))
        recipe=saved_story.build(report,"archive")
        draft=saved_story.canonical(recipe)+b"\n"
        data=studio.export_csv(report).encode()
        story=studio.render(report,standalone=True).encode()
        valid=studio.reference_manifest(report,recipe)
        self.assertEqual(verify_reference.replay_exact(valid,draft,data,story)["reproduced_artifacts"],4)
        wrong_html=story.replace(b"Metro review",b"Substituted headline")
        m=json.loads(valid)
        m["artifacts"]["story_html_sha256"]=sha256(wrong_html).hexdigest()
        repacked=saved_story.canonical(m)+b"\n"
        self.assertFalse(verify_reference.verify(repacked,draft,data,wrong_html)["source_replayed"])
        with self.assertRaisesRegex(ValueError,"standalone HTML"):
            verify_reference.replay_exact(repacked,draft,data,wrong_html)
        m=json.loads(valid)
        m["source"]["primary_reference"]="https://example.invalid/unrelated"
        with self.assertRaisesRegex(ValueError,"authority manifest"):
            verify_reference.replay_exact(saved_story.canonical(m)+b"\n",draft,data,story)

    def test_catalog_and_standalone_access_paths(self):
        html=studio.source_catalog(None,None)
        self.assertIn("Skip to main content",html)
        self.assertIn("Local source coverage by series",html)
        self.assertIn('scope="row"',html)
        self.assertIn("does not refresh upstream",html)
        self.assertIn("LAUMT481242000000003",html)

    def test_rehashing_substituted_csv_does_not_rebind_original_recipe(self):
        from hashlib import sha256
        import csv
        import io
        current=studio.report(studio.pinned(),"Pinned BLS archive",dict(primary="LAUMT481242000000003",
            comparison="LAUMT482642000000003",start="2026-01",end="2026-02",chart="gap",title="Proof",
            annotation="",annotation_period=""))
        doc=saved_story.build(current,"archive")
        recipe=saved_story.canonical(doc)+b"\n"
        story=studio.render(current,True).encode()
        valid=studio.reference_manifest(current,doc)
        rows=list(csv.reader(io.StringIO(studio.export_csv(current))))
        changed={"value":"4.1","label":"Unrelated metro","role":"comparison","footnote":"Undocumented change"}
        for key,replacement in changed.items():
            cols=[row[:] for row in rows]
            if key=="label":
                for row in cols[1::2]:row[cols[0].index(key)]=replacement
            else:
                cols[1][cols[0].index(key)]=replacement
            stream=io.StringIO()
            csv.writer(stream,lineterminator="\n").writerows(cols)
            body=stream.getvalue().encode()
            repacked=json.loads(valid)
            repacked["artifacts"]["selection_csv_sha256"]=sha256(body).hexdigest()
            with self.subTest(field=key),self.assertRaisesRegex(ValueError,"disagree"):
                verify_reference.verify(saved_story.canonical(repacked),recipe,body,story)

    def test_spreadsheet_safe_provenance_roundtrips_to_frozen_pins(self):
        data=("source,series_id,series_label,unit,adjustment,period,value,published_date,retrieved_date,note\n"
              "+source,series-a,'=leading label,percent,unadjusted,2026-01,4.20,,2026-12-08,=safe footnote\n").encode()
        current=studio.report(data,"Operator-authorized CSV",dict(primary="series-a",comparison="",start="2026-01",end="2026-01",
                  chart="levels",title="Proof",annotation="",annotation_period=""))
        doc=saved_story.build(current,"upload")
        csv_data=studio.export_csv(current).encode()
        self.assertIn(b"'=safe footnote",csv_data)
        actual=verify_reference.verify(studio.reference_manifest(current,doc),saved_story.canonical(doc)+b"\n",csv_data,studio.render(current,True).encode())
        self.assertEqual(actual["recomputed_frozen_period_pins"],1)
