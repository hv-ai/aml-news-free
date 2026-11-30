"""Original Review Desk web interface, hosted in a small Streamlit shell.

The original HTML/CSS controls the full visible news experience. Streamlit
only serves the component and invokes the free Python publisher collector.
"""
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components
from news_backend import snapshot, refresh
from news_briefs import brief, DEFAULT_MODEL
from news_errors import SetupError
import os

SESSION_NEW_BRIEFS = 6  # new (uncached) AI briefs per visit; cached ones are free. Protects the shared daily cap.

st.set_page_config(page_title='Model Risk Review Desk', page_icon='📰', layout='wide', initial_sidebar_state='collapsed')
st.markdown('''<style>
[data-testid="stHeader"], [data-testid="stToolbar"], #MainMenu, footer{display:none!important}
[data-testid="stMainBlockContainer"]{max-width:none!important;padding:0!important}
[data-testid="stMain"]{background:#f7f9f6}
[data-testid="stVerticalBlock"]{gap:0}
iframe[title="risk_news_desk.original_news_ui"]{display:block;border:0;width:100%}
</style>''', unsafe_allow_html=True)
news_ui = components.declare_component('original_news_ui', path=str(Path(__file__).parent/'web'))
if 'news_snapshot' not in st.session_state:
    st.session_state.news_snapshot = snapshot()
def setting(name, default=''):
    try:
        return str(st.secrets.get(name, os.environ.get(name, default))).strip()
    except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        return os.environ.get(name, default).strip()

api_key = setting('GEMINI_API_KEY')
model = setting('GEMINI_MODEL', DEFAULT_MODEL)
payload = {**st.session_state.news_snapshot,
           'brief_result':st.session_state.get('brief_result'),
           'brief_error':st.session_state.get('brief_error'),
           'brief_request':st.session_state.get('brief_request'),
           'ai_available':bool(api_key), 'ai_model':model}
event = news_ui(payload=payload, refreshing=False, key='news_desk', default=None)
if isinstance(event, dict) and isinstance(event.get('nonce'), str):
    if event['nonce'] != st.session_state.get('last_event'):
        st.session_state.last_event = event['nonce']
        if event.get('action') == 'refresh':
            try:
                st.session_state.news_snapshot = refresh()
            except Exception:
                st.session_state.news_snapshot = {**st.session_state.news_snapshot, 'refresh_error':'The sources could not be refreshed. Showing the saved archive.'}
            st.rerun()
        elif event.get('action') == 'brief':
            item_id, category = event.get('item_id'), event.get('category')
            st.session_state.brief_request = {'item_id':item_id, 'category':category, 'nonce':event['nonce']}
            st.session_state.brief_result = None
            st.session_state.brief_error = None
            try:
                if not isinstance(item_id, str) or not isinstance(category, str):
                    raise SetupError('Select a story from the news list.')
                used = st.session_state.get('new_briefs', 0)
                def charge_attempt():
                    st.session_state.new_briefs = st.session_state.get('new_briefs', 0) + 1
                st.session_state.brief_result = brief(item_id, category, api_key, model,
                    allow_new=used < SESSION_NEW_BRIEFS, on_new_call=charge_attempt)
            except SetupError as exc:
                st.session_state.brief_error = str(exc)
            except Exception:
                st.session_state.brief_error = 'The brief could not be prepared. Please retry or read the original announcement.'
            st.rerun()
