"""Independent offline check of exact downloaded M06 reference artifacts."""
import argparse
import csv
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import io
from itertools import product
import json
from pathlib import Path
import re

CAP=1_100_000
MONTH=re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
DECIMAL=re.compile(r"[+-]?[0-9]{1,12}(?:\.[0-9]{1,6})?")
ARTIFACTS=("draft_json_sha256","selection_csv_sha256","story_html_sha256")


def read(path):
    if not path.is_file():
        raise ValueError("Choose the local export file.")
    with path.open("rb") as f:data=f.read(CAP+1)
    if not 1<=len(data)<=CAP:
        raise ValueError("Local export exceeds the verification limit or is empty.")
    return data


def obj(raw):
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d:raise ValueError("Duplicate JSON fields.")
            d[k]=v
        return d
    return json.loads(raw,object_pairs_hook=unique)



def digest(doc):
    return sha256(json.dumps(doc,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")).hexdigest()


def originals(text):
    # Spreadsheet-safe CSV apostrophe-prefixing is ambiguous if the original
    # string began with an apostrophe. The frozen recipe, not a guess, binds
    # whichever one was used. The exported CSV itself is never desanitized.
    return (text,text[1:]) if len(text)>1 and text[0]=="'" and text[1] in "=-+@" else (text,)


def stable(value):
    return format(value.normalize(),"f") if value is not None else None

def verify(manifest, draft, data, story):
    m=obj(manifest)
    if (type(m) is not dict or set(m)!={"schema","artifacts","selection","source","scope"}
            or m["schema"]!="m06-reference-manifest.1" or set(m["artifacts"])!=set(ARTIFACTS)
            or set(m["source"])!={"mode","csv_sha256","upstream_sha256","retrieved_utc","edition_date","primary_reference"}
            or set(m["selection"])!={"series_ids","unit","adjustment","start","end","matched_months"}):
        raise ValueError("Invalid M06 reference manifest.")
    for key,blob in zip(ARTIFACTS,(draft,data,story)):
        if m["artifacts"][key]!=sha256(blob).hexdigest():
            raise ValueError(f"Artifact fingerprint mismatch: {key}.")
    doc=obj(draft)
    if doc.get("schema")!="m06.story-draft.1" or digest({k:v for k,v in doc.items() if k!="recipe_sha256"})!=doc.get("recipe_sha256"):
        raise ValueError("Draft contents do not match the frozen recipe fingerprint.")
    selected=m["selection"]
    ids=selected["series_ids"]
    if type(ids) is not list or len(ids) not in (1,2) or not all(isinstance(k,str) for k in ids) or len(set(ids))!=len(ids):
        raise ValueError("Invalid selected series identities.")
    expected={"primary":ids[0],"comparison":ids[1] if len(ids)==2 else ""}
    if any(doc["settings"][k]!=v for k,v in (expected|{"start":selected["start"],"end":selected["end"]}).items()):
        raise ValueError("Manifest selection disagrees with the draft.")
    if any(doc["source"][k]!=m["source"][k] for k in doc["source"]):
        raise ValueError("Manifest input fingerprints disagree with the draft.")
    cells={}; series_meta={}
    reader=csv.DictReader(io.StringIO(data.decode("utf-8"),newline=""),strict=True)
    expected_columns=("period","role","series_id","label","unit","seasonal_adjustment","value","reported",
                     "published_date","retrieved_date","footnote","source","source_csv_sha256")
    if tuple(reader.fieldnames or ())!=expected_columns:raise ValueError("Unexpected reference CSV columns.")
    for row in reader:
        if None in row or any(v is None for v in row.values()):raise ValueError("Malformed reference row.")
        month=row["period"]
        if not MONTH.fullmatch(month) or not selected["start"]<=month<=selected["end"]:raise ValueError("Unexpected period.")
        key=row["series_id"]
        if (key not in selected["series_ids"] or row["source_csv_sha256"]!=m["source"]["csv_sha256"]
            or row["unit"]!=selected["unit"] or row["seasonal_adjustment"]!=selected["adjustment"]):
            raise ValueError("Unexpected source, unit, adjustment or series.")
        expected_role="primary" if key==selected["series_ids"][0] else "comparison"
        if row["role"]!=expected_role:raise ValueError("Reference CSV arm role disagrees with the draft.")
        fields=(row["source"],row["label"],row["unit"],row["seasonal_adjustment"])
        if series_meta.setdefault(key,fields)!=fields:raise ValueError("Reference CSV changes metadata within a series.")
        pair=cells.setdefault(month,{})
        if key in pair: raise ValueError("Duplicate selected series and month.")
        if row["reported"] not in ("True","False") or bool(row["value"])!=(row["reported"]=="True"):
            raise ValueError("Observation and missingness indicators disagree.")
        if row["value"] and not DECIMAL.fullmatch(row["value"]):raise ValueError("Invalid bounded reference decimal.")
        x=Decimal(row["value"]) if row["value"] else None
        if x is not None and not x.is_finite():raise ValueError("Nonfinite reference value.")
        pair[key]=(x,row["published_date"],row["retrieved_date"],row["footnote"])
    if sorted(cells)!=sorted(doc["selected_period_pins"]) or any(set(v)!=set(selected["series_ids"]) for v in cells.values()):
        raise ValueError("Export lacks exact selected month and series coverage.")
    for month,v in cells.items():
        possibilities=[[(stable(x),pub,taken,note) for note in originals(safe_note)]
                       for x,pub,taken,safe_note in (v[key] for key in ids)]
        if not any(digest(items)==doc["selected_period_pins"][month] for items in product(*possibilities)):
            raise ValueError(f"Reference CSV values or provenance disagree with the frozen draft in {month}.")
    sources=[[tuple((a,b,unit,adjust)) for a,b in product(originals(source),originals(label))]
             for source,label,unit,adjust in (series_meta[key] for key in ids)]
    if not any(digest({"ids":ids,"sources":basis,"chart":doc["settings"]["chart"],"periods":doc["selected_period_pins"]})==doc["basis_sha256"]
               for basis in product(*sources)):
        raise ValueError("Reference CSV sources or labels disagree with the frozen story basis.")
    matched=[(month,*(v[key][0] for key in ids)) for month,v in sorted(cells.items()) if all(t[0] is not None for t in v.values())]
    if len(selected["series_ids"])==2:
        if len(matched)!=selected["matched_months"]:raise ValueError("Matched-month count disagrees.")
        last={"month":matched[-1][0],"comparison_minus_primary":str(matched[-1][2]-matched[-1][1])} if matched else None
    else:
        last=None
    return {"verified":True,"calendar_months":len(cells),"matched_months":len(matched) if len(selected["series_ids"])==2 else None,
            "recomputed_frozen_period_pins":len(cells),
            "latest_matched_difference":last,"source_replayed":False,
            "scope":"Local downloaded bytes and export consistency only. Authority receipt and HTML are not reproduced; upstream not contacted."}


def replay_exact(manifest,draft,data,story,source_path=None):
    """Re-render from the author's same local normalized input, not from ZIP checksums."""
    import saved_story
    import studio
    import noaa_refresh
    import editorial

    receipt=verify(manifest,draft,data,story)
    frozen=saved_story.read(draft)
    mode=frozen["source"]["mode"]
    if (mode=="archive" and source_path is not None) or (mode=="upload" and source_path is None):
        raise ValueError("Pinned archive needs no source path. An upload requires the matching original local source.")
    bls=(studio.snapshot(source_path) if source_path else editorial.expected_baseline(studio.snapshot,studio.ROOT)) if mode=="snapshot" else None
    noaa=(noaa_refresh.snapshot(source_path) if source_path else editorial.bundled_noaa(studio.ROOT)) if mode=="noaa" else None
    upload=read(source_path).decode("utf-8") if mode=="upload" else ""
    raw,label,metadata=studio.selected_source(mode,upload,bls,noaa)
    if sha256(raw).hexdigest()!=frozen["source"]["csv_sha256"]:
        raise ValueError("Selected local source does not match the frozen recipe. Reattach the original source.")
    current=studio.report(raw,label,saved_story.reselect(frozen),metadata)
    fresh=saved_story.build(current,mode,frozen["previous_recipe_sha256"])
    expected=(studio.reference_manifest(current,fresh),saved_story.canonical(fresh)+b"\n",
              studio.export_csv(current).encode("utf-8"),studio.render(current,standalone=True).encode("utf-8"))
    for label,provided,recomputed in zip(("draft","selected CSV","standalone HTML","authority manifest"),
                                         (draft,data,story,manifest),(expected[1],expected[2],expected[3],expected[0])):
        if provided!=recomputed:
            raise ValueError(f"Offline replay does not reproduce the exact {label}. Use the matching source and Studio revision.")
    return receipt | {"source_replayed":True,"reproduced_artifacts":4,
                      "scope":"Exact local source, authority receipt where present, and export replay. Upstream not contacted; not a signature or independent verification of origin."}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for field in ("manifest","draft","selection","story"):p.add_argument(field,type=Path)
    p.add_argument("--exact-source",action="store_true",help="Rebuild all four exports against the matching local input")
    p.add_argument("--source-path",type=Path,help="Original local BLS/NOAA snapshot or uploaded CSV when not matching a bundled edition")
    a=p.parse_args()
    if a.source_path and not a.exact_source:p.error("--source-path requires --exact-source")
    try:
        files=[read(getattr(a,k)) for k in ("manifest","draft","selection","story")]
        result=replay_exact(*files,source_path=a.source_path) if a.exact_source else verify(*files)
        print(json.dumps(result,indent=2))
    except (OSError,ValueError,AttributeError,KeyError,TypeError,IndexError,RecursionError,csv.Error,InvalidOperation) as e:
        p.exit(2,f"Refused: {e}\n")


if __name__=="__main__":main()
