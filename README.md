# Resoconto UAP - il resoconto del venerdi

Ogni venerdi alle 06:00 UTC questo repository genera da solo un resoconto sulle notizie
UAP/UFO piu rilevanti della settimana, pubblica il sito e manda l'email con i link alle fonti.

- **Il sito**: https://akramelallouchi-design.github.io/resoconto-uap/
- **Il motore**: `pipeline/run.py` (raccolta, filtri, rendering, PDF, email)
- **Il calendario**: `.github/workflows/weekly.yml`

## Come si usa

Non serve fare niente: il workflow parte da solo. Per forzare un'edizione subito vai su
**Actions -> Resoconto UAP - edizione del venerdi -> Run workflow**.

## Segreti richiesti

| Nome | A cosa serve |
|---|---|
| `MAIL_TO` | destinatario dell'email |
| `SMTP_USER` | indirizzo Gmail mittente |
| `SMTP_PASS` | password per le app di Gmail (16 caratteri) |
| `LLM_API_KEY` | opzionale: riassunti scritti in italiano |

Senza `SMTP_PASS` il sito si aggiorna lo stesso e l'email viene solo salvata come anteprima.

## Come cambiare le fonti

Tutto in `pipeline/config.json`: `bing_queries`, `feeds`, `hard_terms`, `max_items`,
`window_days`, `recipient`.

## Limiti noti

- war.gov, aaro.mil e dia.mil bloccano le richieste automatiche: il report lo segnala,
  ma i link restano validi dal browser.
- Senza `LLM_API_KEY` le voci sono titoli e prime righe delle fonti, non testi riscritti.
- I dati sono pubblici: repository pubblico, sito pubblico.
