#!/usr/bin/env python3
"""
Dossier documenti — pagina tematica del sito.

Genera `pipeline/out/dossier.html` da `pipeline/dossier.json` e aggiunge il link
alla pagina in tutte le edizioni gia' generate. Va eseguito dopo run.py, perche'
lavora sui file presenti in out/.
"""

import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
DATA_FILE = ROOT / "dossier.json"


def esc(t):
    return html.escape(t or "")


def esc_attr(t):
    return html.escape(t or "", quote=True)


CSS = """
:root{--bg:#06080b;--panel:#0e131a;--line:rgba(255,255,255,.1);--text:#e8edf4;
--muted:#8e9bab;--muted2:#697687;--amber:#f5b544;--cyan:#4fd6d0}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);
font:16px/1.65 -apple-system,Segoe UI,Inter,Roboto,Helvetica,Arial,sans-serif;
background-image:radial-gradient(900px 480px at 80% -10%,rgba(79,214,208,.10),transparent 60%),
radial-gradient(760px 420px at 5% 0%,rgba(245,181,68,.08),transparent 60%)}
.w{max-width:960px;margin:0 auto;padding:0 24px}
header{border-bottom:1px solid var(--line);padding:20px 0}
.brand{font:700 12px/1 ui-monospace,Menlo,monospace;letter-spacing:2.4px;text-transform:uppercase}
.brand span{color:var(--muted2);font-weight:400;letter-spacing:.5px;text-transform:none}
.brand a{color:var(--amber);text-decoration:none}
.hero{padding:58px 0 34px;border-bottom:1px solid var(--line)}
.kick{font:600 11px/1 ui-monospace,Menlo,monospace;letter-spacing:2px;text-transform:uppercase;color:var(--amber);margin:0 0 16px}
h1{font-size:clamp(28px,5vw,42px);line-height:1.08;letter-spacing:-1px;margin:0 0 16px}
h1 em{font-style:normal;background:linear-gradient(96deg,#f5b544,#4fd6d0);-webkit-background-clip:text;background-clip:text;color:transparent}
.lede{color:var(--muted);max-width:70ch;margin:0;font-size:16.5px}
section{padding:46px 0;border-bottom:1px solid var(--line)}
.cat-head{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap;margin-bottom:6px}
h2{font-size:19px;letter-spacing:-.2px;margin:0;font-weight:700}
.count{font:11px/1 ui-monospace,Menlo,monospace;color:var(--muted2);letter-spacing:1px}
.cat-note{color:var(--muted);font-size:14.5px;margin:0 0 22px;max-width:82ch}
.doc{border-left:2px solid var(--amber);background:var(--panel);padding:18px 20px;margin-bottom:14px;border-radius:3px}
.doc .meta{font:10px/1 ui-monospace,Menlo,monospace;letter-spacing:1.2px;color:var(--muted2);text-transform:uppercase;margin-bottom:8px;display:flex;gap:10px;flex-wrap:wrap}
.doc .src{color:var(--cyan)}
.doc h3{margin:0 0 8px;font-size:17px;line-height:1.32;font-weight:600}
.doc p{margin:0 0 10px;color:var(--muted);font-size:14.4px}
.doc .why{color:var(--muted2);font-size:13.4px;border-left:2px solid rgba(255,255,255,.14);padding-left:12px;margin:0 0 12px}
.doc a{color:var(--amber);font:11.5px/1 ui-monospace,Menlo,monospace;text-decoration:none;border-bottom:1px solid rgba(245,181,68,.35);padding-bottom:2px}
.doc a:hover{color:#ffd08a}
.note{color:var(--muted2);font-size:12.6px;margin-top:16px;line-height:1.6}
footer{padding:34px 0 56px;color:var(--muted2);font-size:12.6px}
footer a{color:var(--amber);text-decoration:none}
"""


def render_dossier(data, site=None):
    blocks = []
    for cat in data["categories"]:
        docs = []
        for d in cat["docs"]:
            docs.append("""
    <div class="doc">
      <div class="meta"><span class="src">%s</span><span>%s</span><span>%s</span></div>
      <h3>%s</h3>
      <p>%s</p>
      <p class="why">Perché conta: %s</p>
      <a href="%s" target="_blank" rel="noopener">Apri il documento</a>
    </div>""" % (
                esc(d.get("source")), esc(str(d.get("year", ""))), esc(d.get("type", "")),
                esc(d["title"]), esc(d.get("note", "")), esc(d.get("why", "")),
                esc_attr(d["url"]),
            ))
        blocks.append("""
<section id="%s"><div class="w">
  <div class="cat-head"><h2>%s</h2><span class="count">%d documenti</span></div>
  <p class="cat-note">%s</p>%s
</div></section>""" % (esc_attr(cat["id"]), esc(cat["name"]), len(cat["docs"]),
                      esc(cat.get("note", "")), "".join(docs)))

    total = sum(len(c["docs"]) for c in data["categories"])
    back = '<a href="index.html">&larr; torna all\'ultima edizione</a>'
    return """<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s — %s</title>
<meta name="description" content="Documenti su visione remota, trance e plasmoidi, con link alle fonti originali.">
<style>%s</style></head>
<body>
<header><div class="w"><div class="brand"><a href="index.html">RESOCONTO UAP</a> <span>· dossier documenti</span></div></div></header>
<div class="hero"><div class="w">
  <p class="kick">Archivio tematico · %d documenti</p>
  <h1>Le fonti, <em>non le leggende.</em></h1>
  <p class="lede">%s</p>
</div></div>
%s
<footer><div class="w">%s<br><br>
Descrizione di documenti pubblici: un documento citato non è un documento che conferma qualcosa.
Le valutazioni negative sono incluse apposta.</div></footer>
</body></html>""" % (esc(data["title"]), esc(data.get("subtitle", "")), CSS,
                    total, esc(data.get("subtitle", "")), "".join(blocks), back)


OLD_SITE = "https://briefing-uap-1ohwfe.freebuff.site/"


def link_into(pages, prefix=""):
    """Aggiunge il link al dossier e riporta a index.html il ritorno dall'archivio."""
    marker = "archivio delle edizioni</a>"
    addition = ('archivio delle edizioni</a> · '
                '<a href="%sdossier.html" style="color:#f5b544">dossier documenti</a>' % prefix)
    changed = 0
    for page in pages:
        try:
            text = page.read_text(encoding="utf-8")
        except Exception:
            continue
        new = text.replace(OLD_SITE, prefix + "index.html")
        if "dossier.html" not in new and marker in new:
            new = new.replace(marker, addition)
        if new != text:
            page.write_text(new, encoding="utf-8")
            changed += 1
    return changed


def main():
    if not DATA_FILE.exists():
        sys.exit("dossier.json mancante")
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    OUT.mkdir(exist_ok=True)

    (OUT / "dossier.html").write_text(render_dossier(data), encoding="utf-8")
    total = sum(len(c["docs"]) for c in data["categories"])
    print("[dossier] pagina generata: %d documenti in %d sezioni"
          % (total, len(data["categories"])))

    n = link_into(list(OUT.glob("*.html")), "")
    n += link_into(list(OUT.glob("edizioni/*.html")), "../")
    print("[dossier] link aggiunto in %d pagine" % n)


if __name__ == "__main__":
    main()
