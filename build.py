import argparse,csv,json
from pathlib import Path
p=argparse.ArgumentParser(description='Build offline synthetic bus article')
p.add_argument('--output',type=Path,default=Path('article.html'))
a=p.parse_args()
with Path(__file__).with_name('data.csv').open() as f:
 rows=[{**r,'on_time':int(r['on_time']),'scheduled':int(r['scheduled'])} for r in csv.DictReader(f)]
assert len(rows)==4 and len({(r['month'],r['corridor']) for r in rows})==4
assert all(0<=r['on_time']<=r['scheduled'] and r['scheduled']>0 for r in rows)
root=Path(__file__).parent
page=(root/'template.html').read_text().replace('/* DATA */',json.dumps(rows,separators=(',',':'),ensure_ascii=True)).replace('/* APP */',(root/'story.js').read_text())
a.output.write_text(page)
