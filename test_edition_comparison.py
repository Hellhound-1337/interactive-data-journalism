import csv
import io
import unittest

import saved_story
import studio

A="LAUMT481242000000003"
H="LAUMT482642000000003"


class SameStoryEditions(unittest.TestCase):
    def setUp(self):
        current=studio.report(studio.pinned(),"Pinned BLS archive",{
            "primary":A,"comparison":H,"start":"2026-08","end":"2026-11","chart":"gap","title":"Rate copies",
            "annotation":"","annotation_period":""})
        self.d=saved_story.build(current,"archive")

    def altered(self,bad_unit=False):
        out=io.StringIO(newline="")
        w=csv.writer(out)
        rows=list(csv.reader(studio.pinned().decode().splitlines()))
        w.writerow(rows[0])
        for row in rows[1:]:
            if row[1]==A and row[5]=="2026-09":row[6]=""
            if row[1]==H and row[5]=="2026-08":row[6]="5.1"
            if bad_unit and row[1]==A:row[3]="index"
            w.writerow(row)
        w.writerow(("U.S. Bureau of Labor Statistics",H,"Houston metro","percent","unadjusted","2026-10","4.2","","2026-12-08","Pinned LAUS official subset"))
        return out.getvalue().encode(),{"retrieved_utc":"2026-12-08T21:15:24Z"}

    def test_changes_missingness_and_same_source_binding(self):
        before=saved_story.canonical(self.d)
        actual=studio.compare_editions(self.d,self.altered())
        self.assertEqual(actual["counts"],{"unchanged":2,"value_changed":1,"newly_reported":1,"no_longer_reported":1,"missing_in_both":3})
        changed=next(row for row in actual["rows"] if row["state"]=="value_changed")
        self.assertEqual(changed["difference_percentage_points"],"0.1")
        self.assertEqual(saved_story.canonical(self.d),before)
        self.assertEqual(actual["original_recipe_sha256"],self.d["recipe_sha256"])

    def test_wrong_basis_or_missing_retained_copy_refuses(self):
        with self.assertRaises(ValueError):studio.compare_editions(self.d,None)
        with self.assertRaises(ValueError):studio.compare_editions(self.d,self.altered(True))
        with self.assertRaises(ValueError):studio.compare_editions(self.d|{"source":{"mode":"noaa"}},self.altered())
