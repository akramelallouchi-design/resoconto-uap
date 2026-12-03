#!/usr/bin/env python3
"""
Briefing UAP — pipeline settimanale.

Cosa fa, in ordine:
  1. raccoglie notizie reali (Bing News RSS + feed diretti) e verifica le pagine ufficiali
  2. scarta quello che e' gia' stato pubblicato nelle edizioni precedenti
  3. mette in fila le voci piu' rilevanti della settimana
  4. genera l'edizione: pagina web, archivio, PDF e HTML per l'email
  5. invia l'email (o la salva in anteprima se DRY_RUN=1)

Variabili d'ambiente opzionali:
  SMTP_USER / SMTP_PASS        invio via Gmail (password per le app)
  MAIL_TO                      destinatario (default: config.json)
  LLM_API_KEY / LLM_BASE_URL / LLM_MODEL
                               riassunti in italiano con un modello compatibile OpenAI
  DRY_RUN=1                    non invia nulla, scrive solo l'anteprima
  SITE_URL                     indirizzo pubblico del sito (per i link nelle email)
"""

import email.utils
import html
import json
import os
import re
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser
import requests

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
DATA = ROOT / "data"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

AMBER = "#b8860b"


# --------------------------------------------------------------------------- utils
def log(msg):
    print("[briefing] %s" % msg, flush=True)


def load_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def strip_tags(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def clean_title(title):
    """I titoli dei feed finiscono con ' - Testata': lo togliamo."""
    return re.sub(r"\s+-\s+[^-]{2,40}$", "", (title or "").strip())


def clean_summary(title, text):
    """Se il riassunto e' solo il titolo ripetuto, non serve a niente."""
    text = (text or "").strip()
    if not text:
        return ""
    t_words, s_words = story_key(title), story_key(text)
    if t_words and s_words:
        overlap = len(t_words & s_words) / float(len(t_words))
        if overlap >= 0.85:
            return ""
    return text


def norm_key(text):
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def domain_of(url):
    try:
        return urllib.parse.urlparse(url).netloc.replace("www.", "")
    except Exception:
        return ""


def parse_date(entry):
    for field in ("published", "updated"):
        raw = entry.get(field)
        if not raw:
            continue
        try:
            dt = email.utils.parsedate_to_datetime(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except Exception:
            continue
    return datetime.now(timezone.utc)


def fetch_text(url, timeout=25):
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "en,it"},
                         timeout=timeout)
        return r.status_code, r.text
    except Exception as exc:  # rete assente, DNS, timeout
        log("errore su %s: %s" % (url, exc))
        return 0, ""


# --------------------------------------------------------------------------- 1. raccolta
def resolve_link(url, cache):
    """Alcuni feed danno link di rimbalzo (bing.com/apiclick): seguiamo il redirect
    per arrivare all'indirizzo della testata, cosi' il link e' pulito e leggibile."""
    if url in cache:
        return cache[url]
    final = url
    if "bing.com" in url or "news.google.com" in url:
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=15,
                             allow_redirects=True)
            if r.url and "bing.com" not in r.url:
                final = r.url
        except Exception:
            pass
    cache[url] = final
    return final


def collect_news(cfg, seen):
    """Raccoglie da Bing News (descrizioni reali) e dai feed diretti sul tema."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=cfg.get("window_days", 9))
    items, blocked, link_cache = [], [], {}

    sources = []
    for q in cfg.get("bing_queries", []):
        sources.append({
            "name": "bing:%s" % q["q"],
            "url": "https://www.bing.com/news/search?" + urllib.parse.urlencode(
                {"q": q["q"], "format": "RSS", "setlang": q.get("setlang", "en")}),
            "required": [],
        })
    for f in cfg.get("feeds", []):
        sources.append({"name": f["name"], "url": f["url"],
                        "required": [w.lower() for w in f.get("required", [])]})

    for src in sources:
        status, body = fetch_text(src["url"])
        if status != 200 or not body:
            blocked.append(src["url"])
            log("fonte non raggiungibile: %s" % src["name"])
            continue
        feed = feedparser.parse(body)
        kept = 0
        for entry in feed.entries:
            when = parse_date(entry)
            if when < cutoff:
                continue
            title = clean_title(entry.get("title", ""))
            link = entry.get("link", "")
            if not title or not link:
                continue
            summary = clean_summary(title, strip_tags(entry.get("summary", ""))[:800])
            if src["required"]:
                haystack = (title + " " + summary).lower()
                if not any(w in haystack for w in src["required"]):
                    continue
            if norm_key(title) in seen:
                continue
            link = resolve_link(link, link_cache)
            items.append({
                "title": title,
                "link": link,
                "source": domain_of(link) or src["name"],
                "date": when.strftime("%Y-%m-%d"),
                "when": when,
                "summary": summary,
                "kind": "news",
            })
            kept += 1
        log("fonte %-28s %3d voci utili" % (src["name"], kept))

    # dedup per titolo simile, tenendo la data piu' recente
    unique = {}
    for it in items:
        k = norm_key(it["title"])[:90]
        if k not in unique or it["when"] > unique[k]["when"]:
            unique[k] = it
    return list(unique.values()), blocked


SOCIAL_BLOCK = {"x", "twitter", "reddit", "youtube", "facebook", "instagram",
                "tiktok", "linkedin", "threads", "telegram"}

# aggregatori e syndication: non aggiungono nulla a una testata vera
JUNK_BLOCK = {"msn.com", "soapcentral.com", "bizpacreview.com", "inkl.com",
              "zazoom.it", "curiosmos.com", "newsbreak.com", "flipboard.com"}

STOPWORDS = {"the", "a", "an", "of", "to", "and", "in", "on", "for", "with", "as",
             "at", "by", "from", "is", "are", "was", "were", "new", "says", "said",
             "after", "over", "its", "it", "this", "that", "di", "il", "la", "le", "lo"}


def is_social(item):
    """Fuori i post social: non sono fonti verificabili."""
    src = (item.get("source") or "").strip().lower()
    link = (item.get("link") or "").lower()
    return src in SOCIAL_BLOCK or any("//" + s + "." in link for s in SOCIAL_BLOCK)


def story_key(title):
    words = {w for w in re.findall(r"[a-z0-9]+", (title or "").lower())
             if len(w) > 2 and w not in STOPWORDS}
    return words


def similar(a, b, threshold=0.42):
    """Due titoli parlano della stessa storia? (Jaccard sulle parole chiave)"""
    wa, wb = story_key(a), story_key(b)
    if not wa or not wb:
        return False
    return len(wa & wb) / float(len(wa | wb)) >= threshold


def dedupe_stories(items):
    """Tiene una sola voce per storia, preferendo la testata piu' nota."""
    preferred = ["new york post", "reuters", "associated press", "ap", "bbc", "guardian",
                 "cbs", "nbc", "abc", "cnn", "newsnation", "the hill", "politico",
                 "washington post", "wall street journal", "space.com", "scientific american"]

    def rank(it):
        src = (it.get("source") or "").lower()
        bonus = 0 if any(p in src for p in preferred) else 1
        return (bonus, -int(it["when"].timestamp()))

    kept = []
    for it in sorted(items, key=rank):
        if any(similar(it["title"], k["title"]) for k in kept):
            continue
        kept.append(it)
    return kept


def score(item, terms):
    text = (item["title"] + " " + item["summary"]).lower()
    s = sum(3 if t in text else 0 for t in terms)
    if item["kind"] == "official":
        s += 6
    return s


def select(items, cfg):
    limit = cfg.get("max_items", 7)
    terms = [t.lower() for t in cfg.get("priority_terms", [])]
    ranked = sorted(items, key=lambda i: (score(i, terms), i["when"]), reverse=True)

    picked, per_source = [], {}
    for it in ranked:
        # il raggruppamento va fatto sulla testata, non sul dominio del link
        dom = (it.get("source") or "").strip().lower() or domain_of(it["link"])
        if per_source.get(dom, 0) >= 2 and len(ranked) > limit:
            continue
        picked.append(it)
        per_source[dom] = per_source.get(dom, 0) + 1
        if len(picked) >= limit:
            break
    picked.sort(key=lambda i: i["when"], reverse=True)
    return picked


def check_official(cfg):
    """Verifica quali archivi ufficiali rispondono e segnala quelli che bloccano i bot."""
    rows = []
    for page in cfg.get("official_pages", []):
        status, body = fetch_text(page["url"], timeout=20)
        ok = status == 200 and len(body) > 500
        rows.append({
            "name": page["name"],
            "url": page["url"],
            "status": status,
            "reachable": ok,
            "note": "" if ok else "accesso automatico bloccato (si apre normalmente dal browser)",
        })
    log("pagine ufficiali raggiungibili: %d/%d" % (sum(r["reachable"] for r in rows), len(rows)))
    return rows


# --------------------------------------------------------------------------- 2. riassunti
def llm_summaries(items):
    """Se c'e' una chiave LLM, chiede un riassunto in italiano; altrimenti niente."""
    key = os.environ.get("LLM_API_KEY")
    if not key:
        return items
    base = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.environ.get("LLM_MODEL", "gpt-4o-mini")
    for it in items:
        prompt = (
            "Scrivi in italiano 2 frasi asciutte su questa notizia UAP. "
            "Niente enfasi, niente ipotesi, solo cio' che l'articolo afferma. "
            "Se il testo non basta, scrivi una sola frase fattuale.\n\n"
            "TITOLO: %s\nTESTO: %s" % (it["title"], it["summary"][:1200])
        )
        try:
            r = requests.post(
                base + "/chat/completions",
                headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
                json={"model": model, "temperature": 0.2,
                      "messages": [{"role": "user", "content": prompt}]},
                timeout=60,
            )
            if r.status_code == 200:
                it["it_summary"] = r.json()["choices"][0]["message"]["content"].strip()
        except Exception as exc:
            log("riassunto non disponibile: %s" % exc)
            break
    return items


# --------------------------------------------------------------------------- 3. rendering
def esc(t):
    return html.escape(t or "")


def css():
    return """
:root{--bg:#06080b;--panel:#0e131a;--line:rgba(255,255,255,.1);--text:#e8edf4;
--muted:#8e9bab;--muted2:#697687;--amber:#f5b544;--cyan:#4fd6d0}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);
font:16px/1.65 -apple-system,Segoe UI,Inter,Roboto,Helvetica,Arial,sans-serif;
background-image:radial-gradient(900px 480px at 80% -10%,rgba(79,214,208,.10),transparent 60%),
radial-gradient(760px 420px at 5% 0%,rgba(245,181,68,.08),transparent 60%)}
.w{max-width:940px;margin:0 auto;padding:0 24px}
header{border-bottom:1px solid var(--line);padding:20px 0}
.brand{font:700 12px/1 ui-monospace,Menlo,monospace;letter-spacing:2.4px;text-transform:uppercase}
.brand span{color:var(--muted2);font-weight:400;letter-spacing:.5px;text-transform:none}
.hero{padding:64px 0 40px;border-bottom:1px solid var(--line)}
.kick{font:600 11px/1 ui-monospace,Menlo,monospace;letter-spacing:2px;text-transform:uppercase;color:var(--amber);margin:0 0 16px}
h1{font-size:clamp(28px,5vw,44px);line-height:1.08;letter-spacing:-1px;margin:0 0 18px;max-width:20ch}
h1 em{font-style:normal;background:linear-gradient(96deg,#f5b544,#4fd6d0);-webkit-background-clip:text;background-clip:text;color:transparent}
.lede{color:var(--muted);max-width:64ch;margin:0 0 26px;font-size:16.5px}
.meta{display:flex;flex-wrap:wrap;gap:26px;border-top:1px solid var(--line);padding-top:18px}
.meta div{font:11px/1.5 ui-monospace,Menlo,monospace;color:var(--muted2);letter-spacing:.6px}
.meta b{display:block;color:var(--text);font:600 14px/1.4 -apple-system,Segoe UI,sans-serif;letter-spacing:0;margin-top:4px}
section{padding:52px 0;border-bottom:1px solid var(--line)}
h2{font-size:13px;letter-spacing:1.8px;text-transform:uppercase;color:var(--amber);margin:0 0 22px;font-weight:700}
.item{border-left:2px solid var(--amber);background:var(--panel);padding:18px 20px;margin-bottom:14px;border-radius:3px}
.item .top{font:10px/1 ui-monospace,Menlo,monospace;letter-spacing:1.2px;color:var(--muted2);text-transform:uppercase;margin-bottom:8px;display:flex;gap:10px;flex-wrap:wrap}
.item .src{color:var(--cyan)}
.item h3{margin:0 0 8px;font-size:17.5px;line-height:1.32;font-weight:600}
.item p{margin:0 0 10px;color:var(--muted);font-size:14.5px}
.item a{color:var(--amber);font:11.5px/1 ui-monospace,Menlo,monospace;text-decoration:none;border-bottom:1px solid rgba(245,181,68,.35);padding-bottom:2px}
table{width:100%;border-collapse:collapse;font-size:13.6px}
th{text-align:left;font:500 10px/1 ui-monospace,Menlo,monospace;letter-spacing:1.4px;text-transform:uppercase;color:var(--muted2);padding:11px 12px;border-bottom:1px solid rgba(255,255,255,.16)}
td{padding:11px 12px;border-bottom:1px solid var(--line);color:var(--muted)}
td a{color:var(--cyan);text-decoration:none}
.ok{color:#7ee0a8}.ko{color:#ff9a90}
.note{color:var(--muted2);font-size:12.6px;margin-top:16px;line-height:1.6}
footer{padding:34px 0 56px;color:var(--muted2);font-size:12.6px}
.arch a{display:block;color:var(--text);text-decoration:none;padding:12px 0;border-bottom:1px solid var(--line);font-size:14.6px}
.arch a small{color:var(--muted2);font:11px/1 ui-monospace,Menlo,monospace;display:block;margin-top:4px}
"""


def item_block(it):
    body = it.get("it_summary") or it["summary"]
    if body and len(body) > 380:
        body = body[:380].rsplit(" ", 1)[0] + "…"
    when = datetime.strptime(it["date"], "%Y-%m-%d").strftime("%d.%m.%Y")
    return """
    <div class="item">
      <div class="top"><span class="src">%s</span><span>%s</span></div>
      <h3>%s</h3>
      %s
      <a href="%s" target="_blank" rel="noopener">Apri la fonte ↗</a>
    </div>""" % (
        esc(it["source"] or "fonte"), when, esc(it["title"]),
        ("<p>%s</p>" % esc(body)) if body else "",
        esc(it["link"]),
    )


def official_table(rows):
    out = []
    for r in rows:
        state = ('<span class="ok">verificato</span>' if r["reachable"]
                 else '<span class="ko">%s</span>' % esc(r["note"]))
        out.append("<tr><td><a href=\"%s\" target=\"_blank\" rel=\"noopener\">%s</a></td>"
                   "<td>%s</td><td>%s</td></tr>"
                   % (esc(r["url"]), esc(r["name"]), r["status"], state))
    return "\n".join(out)


def render_edition(ed, items, officials, cfg):
    site = os.environ.get("SITE_URL") or cfg.get("site_url", "")
    n = "%02d" % ed["number"]
    items_html = "\n".join(item_block(i) for i in items) or (
        '<p class="note">Settimana senza novita rilevanti sulle fonti controllate. '
        'Non riempiamo il vuoto con rumore: l archivio ufficiale resta aggiornato qui sotto.</p>')
    return """<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Briefing UAP — Edizione %s · %s</title>
<meta name="description" content="Resoconto settimanale e documentato su UAP/UFO: AARO, PURSUE, DIA, CIA, FBI, NSA. Ogni venerdi, con le fonti allegate.">
<style>%s</style></head>
<body>
<header><div class="w"><div class="brand">BRIEFING UAP <span>· venerdì · edizione %s</span></div></div></header>
<div class="hero"><div class="w">
  <p class="kick">Resoconto settimanale documentato · UAP / UFO</p>
  <h1>La settimana UAP, <em>in sette voci e zero rumore.</em></h1>
  <p class="lede">Generato automaticamente ogni venerdì da fonti pubbliche, con i link
  alle fonti primarie. Nessuna affermazione senza un link: se la fonte non c'è, la voce non c'è.</p>
  <div class="meta">
    <div>EDIZIONE<b>%s</b></div>
    <div>DATA<b>%s</b></div>
    <div>PERIODO<b>%s — %s</b></div>
    <div>VOCI<b>%d</b></div>
  </div>
</div></div>
<section><div class="w"><h2>Le voci della settimana</h2>
%s
<p class="note">Le notizie sono titoli e prime righe delle fonti, non nostre interpretazioni.
Prima di condividere una voce, apri la fonte.</p>
</div></section>
<section><div class="w"><h2>Stato degli archivi ufficiali</h2>
<table><thead><tr><th>Archivio</th><th>HTTP</th><th>Stato</th></tr></thead><tbody>
%s
</tbody></table>
<p class="note">Alcuni siti .mil e .gov bloccano le richieste automatiche: il controllo
fallisce, ma la pagina si apre normalmente dal browser. Il link resta valido.</p>
</div></section>
<section><div class="w"><h2>Come funziona</h2>
<p class="note" style="font-size:14px;color:#8e9bab">
Ogni venerdì alle 06:00 UTC un job programmato raccoglie le notizie delle ultime settimane,
scarta quelle già pubblicate, tiene le più rilevanti e rigenera questa pagina, l'archivio
e l'email. Il codice e lo storico delle edizioni stanno nel repository; questa pagina è
il risultato, non l'originale.</p>
</div></section>
<footer><div class="w">
Briefing UAP · edizione %s · %s · <a href="%sarchivio.html" style="color:#f5b544">archivio delle edizioni</a><br>
Descrizione di fonti pubbliche: nessuna conclusione sull'origine dei fenomeni.
</div></footer>
</body></html>""" % (
        n, esc(ed["date_it"]), css(), n, n, esc(ed["date_it"]),
        esc(ed["period_start"]), esc(ed["period_end"]), len(items),
        items_html, official_table(officials), n, esc(ed["date_it"]), esc(site),
    )


def render_archive(editions, cfg):
    site = os.environ.get("SITE_URL") or cfg.get("site_url", "")
    rows = "\n".join(
        '<a href="edizioni/ed-%s-%02d.html">Edizione %02d — %s<small>%s</small></a>'
        % (e["date"], e["number"], e["number"], esc(e["date_it"]), esc(e.get("headline", "")))
        for e in sorted(editions, key=lambda x: x["date"], reverse=True)
    )
    return """<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Archivio — Briefing UAP</title><style>%s</style></head>
<body>
<header><div class="w"><div class="brand">BRIEFING UAP <span>· archivio</span></div></div></header>
<section><div class="w">
<h2>Edizioni pubblicate</h2>
<div class="arch">%s</div>
<p class="note"><a href="%s" style="color:#f5b544">← torna all'ultima edizione</a></p>
</div></section>
</body></html>""" % (css(), rows, esc(site))


def render_email(ed, items, cfg):
    site = os.environ.get("SITE_URL") or cfg.get("site_url", "")
    blocks = []
    for it in items:
        body = it.get("it_summary") or it["summary"]
        if body and len(body) > 330:
            body = body[:330].rsplit(" ", 1)[0] + "…"
        blocks.append("""
<div style="border-left:3px solid #b8860b;background:#fff;padding:14px 16px;margin:0 0 12px;">
  <div style="font-family:ui-monospace,Menlo,monospace;font-size:10px;letter-spacing:1.2px;color:#5b6775;text-transform:uppercase;margin-bottom:6px;">
    %s · %s</div>
  <h3 style="margin:0 0 7px;font-size:16.5px;line-height:1.32;color:#161c26;">%s</h3>
  %s
  <div style="font-size:13px;"><a href="%s" style="color:#0f6f8b;">Apri la fonte</a></div>
</div>""" % (esc(it["source"] or "fonte"), esc(it["date"]), esc(it["title"]),
             ("<p style=\"margin:0 0 9px;font-size:14px;color:#34404f;\">%s</p>" % esc(body)) if body else "",
             esc(it["link"])))
    return """<div style="margin:0;padding:0;background:#f4f6f9;">
<div style="max-width:660px;margin:0 auto;padding:26px 20px;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#161c26;font-size:15px;line-height:1.6;">
<div style="border-bottom:3px solid #f5b544;padding-bottom:13px;margin-bottom:22px;">
  <div style="font-family:ui-monospace,Menlo,monospace;font-size:11px;letter-spacing:2px;color:#8a6a1f;text-transform:uppercase;">Briefing UAP · il resoconto del venerdì</div>
  <h1 style="font-size:24px;line-height:1.2;margin:8px 0 5px;">Edizione %02d — %s</h1>
  <div style="font-size:13px;color:#5b6775;">Periodo %s — %s · %d voci</div>
</div>
%s
<div style="margin-top:26px;padding-top:16px;border-top:1px solid #dde3ea;font-size:12.6px;color:#78848f;">
  <a href="%s" style="color:#0f6f8b;">L'edizione sul sito, con l'archivio delle fonti ufficiali</a><br><br>
  Titoli e prime righe delle fonti, con i link: nessuna conclusione sull'origine dei fenomeni.
</div>
</div></div>""" % (ed["number"], esc(ed["date_it"]), esc(ed["period_start"]),
                    esc(ed["period_end"]), len(items), "\n".join(blocks), esc(site))


def render_pdf(path, ed, items):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import (BaseDocTemplate, Frame, PageTemplate,
                                    Paragraph, Spacer)
    ink = colors.HexColor("#161C26")
    muted = colors.HexColor("#5B6775")
    amber = colors.HexColor("#B8860B")
    m = 18 * mm
    doc = BaseDocTemplate(str(path), pagesize=A4, leftMargin=m, rightMargin=m,
                          topMargin=m, bottomMargin=m,
                          title="Briefing UAP — edizione %02d" % ed["number"])
    doc.addPageTemplates([PageTemplate(
        id="p", frames=[Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height)])])

    s_kick = ParagraphStyle("k", fontName="Helvetica-Bold", fontSize=7.6,
                            textColor=amber, spaceAfter=6)
    s_title = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=20, leading=23,
                             textColor=ink, spaceAfter=4)
    s_sub = ParagraphStyle("s", fontName="Helvetica", fontSize=8.6, leading=12,
                           textColor=muted, spaceAfter=10)
    s_h = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=10.4, leading=13,
                         textColor=ink, spaceAfter=2)
    s_meta = ParagraphStyle("m", fontName="Courier", fontSize=7.2, leading=10,
                            textColor=muted, spaceAfter=3)
    s_body = ParagraphStyle("b", fontName="Helvetica", fontSize=8.7, leading=12,
                            textColor=colors.HexColor("#34404F"), spaceAfter=3)
    s_link = ParagraphStyle("l", fontName="Courier", fontSize=7.2, leading=9.6,
                            textColor=colors.HexColor("#0F6F8B"))

    story = [
        Paragraph("BRIEFING UAP · EDIZIONE %02d · %s" % (ed["number"], ed["date_it"]), s_kick),
        Paragraph("La settimana UAP in %d voci" % len(items), s_title),
        Paragraph("Periodo %s — %s. Titoli e prime righe delle fonti pubbliche, con i link. "
                  "Nessuna conclusione sull'origine dei fenomeni." % (
                      ed["period_start"], ed["period_end"]), s_sub),
    ]
    for it in items:
        story.append(Paragraph("%s · %s" % (esc(it["source"] or "fonte"),
                                            it["date"].replace("-", ".")), s_meta))
        story.append(Paragraph(esc(it["title"]), s_h))
        body = it.get("it_summary") or it["summary"]
        if body:
            if len(body) > 420:
                body = body[:420].rsplit(" ", 1)[0] + "…"
            story.append(Paragraph(esc(body), s_body))
        story.append(Paragraph(
            '<link href="%s" color="#0F6F8B">Apri la fonte ↗</link>' % esc(it["link"]), s_link))
        story.append(Spacer(1, 7))
    doc.build(story)


# --------------------------------------------------------------------------- 4. invio
def send_email(subject, html_body, to, path):
    path.write_text(html_body, encoding="utf-8")
    if os.environ.get("DRY_RUN", "1") == "1":
        log("DRY_RUN attivo: email non inviata, anteprima in %s" % path)
        return "dry-run"

    user = os.environ.get("SMTP_USER")
    pwd = os.environ.get("SMTP_PASS")
    if not user or not pwd:
        log("manca SMTP_USER/SMTP_PASS: email non inviata (anteprima salvata)")
        return "no-credentials"

    import smtplib
    from email.message import EmailMessage

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = to
    msg.set_content("Il tuo client non mostra l'HTML: apri l'edizione sul sito.")
    msg.add_alternative(html_body, subtype="html")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=40) as s:
        s.login(user, pwd)
        s.send_message(msg)
    log("email inviata a %s" % to)
    return "sent"


# --------------------------------------------------------------------------- main
def main():
    cfg = load_json(ROOT / "config.json", {})
    if not (cfg.get("bing_queries") or cfg.get("feeds")):
        sys.exit("config.json mancante o incompleto")

    OUT.mkdir(exist_ok=True)
    (OUT / "edizioni").mkdir(exist_ok=True)
    DATA.mkdir(exist_ok=True)

    seen_data = load_json(DATA / "seen.json", {"titles": []})
    seen = set(seen_data.get("titles", []))
    state = load_json(DATA / "state.json", {"edition": 0})
    editions_index = load_json(DATA / "editions.json", [])

    log("raccolta notizie…")
    news, blocked = collect_news(cfg, seen)
    news = [n for n in news if not is_social(n)]
    news = [n for n in news
            if not any(j in domain_of(n["link"]) for j in JUNK_BLOCK)]
    log("candidate (senza social e aggregatori): %d" % len(news))
    news = dedupe_stories(news)
    log("storie distinte: %d" % len(news))

    hard = [t.lower() for t in cfg.get("hard_terms", [])]
    if hard:
        before = len(news)
        news = [n for n in news
                if any(t in (n["title"] + " " + n["summary"]).lower() for t in hard)]
        log("con aggancio concreto: %d (scartate %d)" % (len(news), before - len(news)))
    officials = check_official(cfg)

    items = select(news, cfg)
    items = llm_summaries(items)
    log("selezionate: %d" % len(items))

    today = datetime.now(timezone.utc)
    number = int(state.get("edition", 0)) + 1
    ed = {
        "number": number,
        "date": today.strftime("%Y-%m-%d"),
        "date_it": today.strftime("%d.%m.%Y"),
        "period_start": (today - timedelta(days=cfg.get("window_days", 9))).strftime("%d.%m.%Y"),
        "period_end": today.strftime("%d.%m.%Y"),
        "headline": items[0]["title"] if items else "settimana senza novita rilevanti",
        "items": [{k: v for k, v in i.items() if k != "when"} for i in items],
    }

    (OUT / "index.html").write_text(render_edition(ed, items, officials, cfg), encoding="utf-8")
    editions_index.append(ed)
    (OUT / "edizioni" / ("ed-%s-%02d.html" % (ed["date"], number))).write_text(
        render_edition(ed, items, officials, cfg), encoding="utf-8")
    (OUT / "archivio.html").write_text(render_archive(editions_index, cfg), encoding="utf-8")
    save_json(DATA / "editions.json", editions_index)

    try:
        render_pdf(OUT / ("briefing-%s-%02d.pdf" % (ed["date"], number)), ed, items)
        log("pdf generato")
    except Exception as exc:
        log("pdf non generato: %s" % exc)

    subject = "Briefing UAP — Edizione %02d · %s" % (number, ed["date_it"])
    result = send_email(subject, render_email(ed, items, cfg),
                        os.environ.get("MAIL_TO") or cfg["recipient"],
                        DATA / "email-preview.html")

    seen_data["titles"] = sorted(set(seen_data.get("titles", [])) |
                                 {norm_key(i["title"]) for i in items})[-4000:]
    save_json(DATA / "seen.json", seen_data)
    save_json(DATA / "state.json", {"edition": number,
                                    "last_run": today.isoformat(),
                                    "last_email": result,
                                    "blocked_feeds": blocked})
    log("edizione %02d pronta · email: %s" % (number, result))


if __name__ == "__main__":
    main()
