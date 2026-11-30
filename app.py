"""Original Review Desk web interface, hosted in a small Streamlit shell.

The original HTML/CSS controls the full visible news experience. Streamlit
only serves the component and invokes the free Python publisher collector.
"""
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components
from news_backend import snapshot, refresh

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
event = news_ui(payload=st.session_state.news_snapshot, refreshing=False, key='news_desk', default=None)
if isinstance(event, dict) and event.get('action') == 'refresh' and isinstance(event.get('nonce'), str):
    if event['nonce'] != st.session_state.get('last_refresh_event'):
        st.session_state.last_refresh_event = event['nonce']
        try:
            st.session_state.news_snapshot = refresh()
        except Exception:
            st.session_state.news_snapshot = {**st.session_state.news_snapshot, 'refresh_error':'The sources could not be refreshed. Showing the saved archive.'}
        st.rerun()
