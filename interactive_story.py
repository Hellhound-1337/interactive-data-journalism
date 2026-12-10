"""Build an offline keyboard-operated chart from the pinned M06 BLS story."""
import argparse
import base64
import hashlib
import html
import json
from pathlib import Path
import sys
import story

def build():
    result=story.select(story.source(),story.MONTHS[0],story.MONTHS[-1],None,"month-asc")
    base=story.report(result)
    opts=lambda chosen:"".join(f'<option value="{m}"'+(' selected' if m==chosen else '')+f'>{m}</option>' for m in story.MONTHS)
    controls=f"""
<section aria-labelledby="m06-controls"><h2 id="m06-controls">Explore the matched months</h2>
<p><label for="m06-start">First month</label> <select id="m06-start">{opts(story.MONTHS[0])}</select>
<label for="m06-end">Last month</label> <select id="m06-end">{opts(story.MONTHS[-1])}</select>
<label for="m06-mode">Comparison</label> <select id="m06-mode">
<option value="rates">Both metro rates (%)</option><option value="gap">Houston minus Austin (percentage points)</option>
</select> <button id="m06-reset" type="button">Reset selection</button></p>
<p id="m06-status" role="status" aria-live="polite">January–September 2026. The full table is available without scripts.</p>
<figure id="m06-figure" hidden><figcaption id="m06-caption"></figcaption>
<svg id="m06-chart" aria-hidden="true" focusable="false" width="100%" viewBox="0 0 620 100"></svg>
</figure></section>
"""
    export='<section><h2>Current selection as CSV</h2><p>Includes vintage, both series, and source checksum.</p><label for="m06-csv">Copyable CSV text</label><br><textarea id="m06-csv" rows="6" cols="40" readonly spellcheck="false">'+html.escape(story.csv_export(result))+'</textarea></section>'
    packed=json.dumps(result,ensure_ascii=True,sort_keys=True,separators=(",",":")).replace("<","\\u003c")
    js=(Path(__file__).with_name("interactive_story.js")).read_text(encoding="utf-8")
    script=f"globalThis.M06_OFFICIAL_STORY={packed};\n"+js
    assert "</script" not in script.lower()
    token=base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return (base.replace("style-src 'unsafe-inline'","style-src 'unsafe-inline'; script-src 'sha256-"+token+"'")
        .replace("</style>"," select,button,textarea{font:inherit;margin:.25rem}textarea{max-width:96%;font-family:monospace}svg{display:block}figure{margin:1rem 0}</style>")
        .replace("<p>"+html.escape(result["observation"])+"</p>","<p><strong>Full-vintage observation:</strong> "+html.escape(result["observation"])+"</p>")
        .replace("<p>Selection: ","<p><strong>Archive snapshot:</strong> ",1)
        .replace('<div class="scroll"',controls+'<div class="scroll"',1)
        .replace("<caption>Selected BLS","<caption id=\"m06-table-caption\">Selected BLS",1)
        .replace("<tbody>","<tbody id=\"m06-rows\">",1)
        .replace("<h2>Sources and limits</h2>",export+"<h2>Sources and limits</h2>")
        .replace("</body>",f"<script>{script}</script></body>"))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.parse_args()
    try:sys.stdout.write(build())
    except (OSError,ValueError) as e:p.exit(2,f"M06 interactive report: {e}\n")

if __name__=="__main__":main()
