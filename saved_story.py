"""Portable, source-bound local story drafts (not source data or signatures)."""
from decimal import Decimal
import hashlib
import json
import re

SCHEMA="m06.story-draft.1"
MAX_BYTES=50_000
DIGEST=re.compile(r"[0-9a-f]{64}",re.ASCII)
MONTH=re.compile(r"(?:19[0-9]{2}|20[0-9]{2})-(?:0[1-9]|1[0-2])",re.ASCII)
ID=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}",re.ASCII)
MODES={"archive","snapshot","noaa","upload"}
SETTINGS={"primary","comparison","start","end","chart","title","annotations"}


def canonical(doc):
    return json.dumps(doc,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")


def digest(doc):
    return hashlib.sha256(canonical(doc)).hexdigest()


def read(raw):
    if not 0<len(raw)<=MAX_BYTES:raise ValueError("Provide a saved story JSON (maximum 50,000 bytes).")
    def pairs(values):
        out={}
        for k,v in values:
            if k in out:raise ValueError("Duplicate key in saved story JSON.")
            out[k]=v
        return out
    try:
        doc=json.loads(raw,object_pairs_hook=pairs)
    except (UnicodeError,RecursionError):
        raise ValueError("Invalid saved story UTF-8 JSON.") from None
    expected={"schema","source","settings","selected_period_pins","basis_sha256","recipe_sha256","previous_recipe_sha256"}
    if type(doc) is not dict or set(doc)!=expected or doc["schema"]!=SCHEMA:
        raise ValueError("This is not a supported M06 saved story.")
    source=doc["source"]
    if type(source) is not dict or set(source)!={"mode","csv_sha256","upstream_sha256","retrieved_utc"} or source["mode"] not in MODES:
        raise ValueError("Unrecognized saved source reference.")
    def is_digest(v):return isinstance(v,str) and bool(DIGEST.fullmatch(v))
    if any(not is_digest(doc[k]) for k in ("basis_sha256","recipe_sha256")) or not is_digest(source["csv_sha256"]):
        raise ValueError("Invalid story or source fingerprint.")
    if doc["previous_recipe_sha256"] is not None and not is_digest(doc["previous_recipe_sha256"]):
        raise ValueError("Invalid previous story fingerprint.")
    if source["mode"] in ("snapshot","noaa"):
        if not is_digest(source["upstream_sha256"]) or not isinstance(source["retrieved_utc"],str) or not re.fullmatch(r"[0-9TZ:+.-]{10,38}",source["retrieved_utc"]):
            raise ValueError("Verified snapshot needs an upstream hash and recorded retrieval time.")
    elif source["upstream_sha256"] is not None or source["retrieved_utc"] is not None:
        raise ValueError("Unexpected upstream receipt reference.")
    fields=doc["settings"]
    if type(fields) is not dict or set(fields)!=SETTINGS:raise ValueError("Invalid saved story settings.")
    for k in ("primary","comparison","start","end","chart","title"):
        if not isinstance(fields[k],str):raise ValueError("Story settings need text.")
    if not ID.fullmatch(fields["primary"]) or (fields["comparison"] and not ID.fullmatch(fields["comparison"])):
        raise ValueError("Invalid saved series ID.")
    if not all(MONTH.fullmatch(fields[k]) for k in ("start","end")) or fields["chart"] not in ("levels","gap"):
        raise ValueError("Invalid saved date or chart settings.")
    if not 1<=len(fields["title"])<=120 or not fields["title"].isprintable():
        raise ValueError("Invalid saved headline.")
    notes=fields["annotations"]
    if not isinstance(notes,list) or len(notes)>5:raise ValueError("Use up to five saved annotations.")
    for note in notes:
        if not isinstance(note,dict) or set(note)!={"period","text"} or not isinstance(note["period"],str) or not MONTH.fullmatch(note["period"]):
            raise ValueError("Invalid saved annotation month.")
        if not isinstance(note["text"],str) or not 1<=len(note["text"])<=220 or not note["text"].isprintable():
            raise ValueError("Invalid saved annotation text.")
    pins=doc["selected_period_pins"]
    if not isinstance(pins,dict) or not 1<=len(pins)<=120 or any(not MONTH.fullmatch(k) or not is_digest(v) for k,v in pins.items()):
        raise ValueError("Invalid saved period fingerprint set.")
    actual=digest({k:v for k,v in doc.items() if k!="recipe_sha256"})
    if actual!=doc["recipe_sha256"]:raise ValueError("Saved story fingerprint does not match its contents.")
    return doc


def number(x):
    # Selected value fingerprints compare numeric precision-independent values.
    return format(x.normalize(),"f") if isinstance(x,Decimal) else x


def build(r, mode, previous=None):
    notes=[{"period":period,"text":txt} for period,txt in r["notes"]]
    settings={"primary":r["ids"][0],"comparison":r["ids"][1] if len(r["ids"])==2 else "",
              "start":r["rows"][0][0],"end":r["rows"][-1][0],"chart":r["mode"],"title":r["title"],"annotations":notes}
    meta=r["receipt"]
    source={"mode":mode,"csv_sha256":r["audit"]["csv_sha256"],
            "upstream_sha256":meta["source_sha256"] if meta else None,
            "retrieved_utc":meta["retrieved_utc"] if meta else None}
    pins={period:digest([[number(v),publication,retrieved,note] for v,publication,retrieved,note in values])
          for period,values,_ in r["rows"]}
    basis=digest({"ids":r["ids"],"sources":r["sources"],"chart":r["mode"],"periods":pins})
    result={"schema":SCHEMA,"source":source,"settings":settings,"selected_period_pins":pins,
            "basis_sha256":basis,"previous_recipe_sha256":previous}
    return result | {"recipe_sha256":digest(result)}


def divergence(old,new):
    left,right=old["selected_period_pins"],new["selected_period_pins"]
    periods=[m for m in sorted(set(left)|set(right)) if left.get(m)!=right.get(m)]
    return {"source_changed":old["source"]!=new["source"],
            "selection_changed":old["basis_sha256"]!=new["basis_sha256"],
            "periods_changed":periods,
            "baseline":old["source"]["csv_sha256"],"candidate":new["source"]["csv_sha256"]}


def reselect(doc):
    s=doc["settings"]
    notes=s["annotations"]
    first,*extra=notes or [{"period":"","text":""}]
    return {k:s[k] for k in ("primary","comparison","start","end","chart","title")} | {
           "annotation_period":first["period"],"annotation":first["text"],
           "additional_notes":"\n".join(n["period"]+"|"+n["text"] for n in extra)}
