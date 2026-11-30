# Model Risk Review Desk — News

Public-source executive briefings for AML, fraud and credit risk, using the original desk interface.

Opening a story reads the announcement and up to two eligible directly linked official PDFs, then asks Google Gemini to write an executive summary, source facts, conditional risk implications and additional PDF findings where supported. Expandable references display original passages and PDF page links. Citation checks establish traceability, not semantic correctness or complete document review.

## Streamlit deployment

Repository `hv-ai/aml-news-free`, branch `main`, entry point `app.py`, Python 3.12.

In **Manage app → Settings → Secrets**, set:

```toml
GEMINI_API_KEY = "replace privately with your key"
GEMINI_MODEL = "gemini-3.5-flash-lite"
```

Use a Google AI Studio project on the free tier without billing enabled if zero spend is required. The application cannot determine the project's billing status. Google sets model availability and free quotas. The app makes no automatic paid-provider fallback or retry, caches successful briefs, and limits attempted model calls per process to 4/minute and 50/day. At most two model calls run concurrently. Each Streamlit session gets six new model attempts; failed attempts count, while shared or cached results do not. Opening a new session resets that session limit, so it is not a per-person quota. Process limits reset when hosting restarts. Public source text is sent to Google; do not use this prototype for confidential documents.

No key is checked into this repository or sent to the client component. Missing-key, quota, source-reading and citation-check failures are explicit. A headline excerpt is never presented as a successful executive brief.

## Local run

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Set the same values in ignored `.streamlit/secrets.toml`, or environment variables.

## Reading limits and coverage

The archive retains all 200 news metadata entries. Conservative grouping displays 193 stories; secondary agency links, publisher filtering and combined risk categories are preserved. Uncertain title variants remain separate. Refresh requests perform at most one real source check every five minutes per running process; overlapping requests return saved results immediately. Source availability varies and is reported in the interface. Announcement reading uses up to 30 substantive paragraphs. PDF extraction reads at most two eligible official documents, 6 MB each, first 50 pages / 160,000 characters each, selecting up to six passages per document. Scanned documents need OCR. Dates, applicability, allegations and proposed/final status require human review.

Cached briefs are read before network access. After an hour, a visit with allowance remaining rechecks the source; unchanged evidence reuses the AI output. Visits at their cap can still open saved briefs, and an unavailable source falls back to a saved brief with a visible notice and original generation timestamp. Numeral checks cover signed decimals and exponent forms but do not establish correct units, scale words, attribution or interpretation. Runtime caches are not durable across hosting rebuilds. No vector database or Replit subscription is required. The original AML-Assistant repository and deployment are unchanged.

## Validation

```sh
python3 -m unittest discover -s tests -q
npm install
npm test
```

Backend and DOM tests cover citation rejection, source/PDF separation, invented figures, cache separation, key isolation, loading, completed briefs, PDF page links and errors. The live provider response must be checked after configuring a valid Gemini key. Browser visual QA is currently unavailable in the development session.
