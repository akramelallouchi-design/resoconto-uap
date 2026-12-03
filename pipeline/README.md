# Come funziona la pipeline

1. **Raccoglie** da Bing News (4 ricerche: inglese e italiano) e da tre feed diretti
   (NewsNation UAP, Disclosure Diaries, Space.com).
2. **Filtra**: via i social (X, Reddit, YouTube...), via gli aggregatori (MSN, Inkl...),
   via le notizie senza aggancio concreto (AARO, Congresso, documenti, radar, FOIA...).
3. **Scarta** quello che e' gia' uscito nelle edizioni precedenti (`data/seen.json`).
4. **Genera** l'edizione: `out/index.html`, `out/archivio.html`, `out/edizioni/`,
   `out/briefing-*.pdf` e l'anteprima email `data/email-preview.html`.
5. **Invia** l'email (o solo l'anteprima, con `DRY_RUN=1`).

## Provarla in locale

```bash
pip install -r pipeline/requirements.txt
DRY_RUN=1 python pipeline/run.py
```

Poi apri `pipeline/out/index.html` nel browser.

## Variabili d'ambiente

| Nome | Effetto |
|---|---|
| `DRY_RUN=1` | non invia email, scrive solo l'anteprima |
| `MAIL_TO` | destinatario |
| `SMTP_USER` / `SMTP_PASS` | invio via Gmail (password per le app) |
| `SITE_URL` | indirizzo pubblico usato nei link |
| `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` | riassunti in italiano |
