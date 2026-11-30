# Model Risk Review Desk — News

A standalone news desk for public AML, fraud, and credit-risk updates. It preserves the original project’s web interface and runs on Streamlit without paid APIs or API keys.

## Deploy on Streamlit Community Cloud

- Repository: `hv-ai/aml-news-free`
- Branch: `main`
- Main file: `app.py`
- Python: 3.12
- Secrets: none

Open https://share.streamlit.io/ and choose **Create app**, then enter the settings above. The repository is private; Streamlit needs permission to read it. App viewer access is configured separately in Streamlit.

## Run locally

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

See `START_HERE.txt` for data coverage, limitations, and verification. Publisher excerpts and keyword categories are not AI-generated. Some configured publishers are currently unavailable; the interface reports their status. Runtime refresh data may be lost when hosting rebuilds.
