"""Public news metadata only. No model, paid API, or vector service."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from html.parser import HTMLParser
from urllib import request, error, parse
import hashlib
import json
import re
import threading
import time
import math
import uuid
import risk_news
import news_sources
import news_errors as svc

ROOT = Path(__file__).resolve().parent
MAX_BYTES = 6_000_000
INDEX_URL = 'https://www.fincen.gov/news/press-releases'
LOCK = threading.Lock()

class TextParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.parts = []; self.skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'): self.skip += 1
        if tag in ('p', 'li', 'br', 'h2', 'h3'): self.parts.append('\n')
    def handle_endtag(self, tag):
        if tag in ('script', 'style'): self.skip = max(0, self.skip - 1)
        if tag in ('p', 'li'): self.parts.append('\n')
    def handle_data(self, text):
        if not self.skip: self.parts.append(text)

def plain(html):
    parser = TextParser(); parser.feed(html)
    return ' '.join(''.join(parser.parts).split())

def fetch_html(url):
    source = news_sources.agency_for_url(url)
    class Redirects(request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            target = news_sources.agency_for_url(newurl)
            if target['publisher'] != source['publisher']:
                raise svc.SetupError('Cross-publisher redirect refused.')
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    req = request.Request(url, headers={'User-Agent': 'RiskNewsDesk/1.0 (public-source research)'})
    try:
        with request.build_opener(Redirects).open(req, timeout=12) as response:
            kind = response.headers.get('Content-Type', '').lower()
            if not any(k in kind for k in ('html', 'xml', 'json')):
                raise svc.SetupError('Unsupported response format.')
            data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES: raise svc.SetupError('Source exceeds download limit.')
            return data.decode('utf-8', errors='replace')
    except error.HTTPError as exc:
        raise svc.SetupError(f'Publisher returned HTTP {exc.code}.') from None
    except (error.URLError, TimeoutError):
        raise svc.SetupError('Publisher could not be reached.') from None

def parse_listing(html):
    source = next(s for s in news_sources.SOURCES if s['publisher'] == 'FinCEN')
    tree = risk_news.Tree(); tree.feed(html); items = []
    def descendants(node):
        stack = [node]
        while stack:
            current = stack.pop()
            yield current
            stack.extend(reversed(current.children))
    for node in tree.nodes:
        if 'fincen-news-article__content' not in node.attrs.get('class', '').split(): continue
        nodes = list(descendants(node))
        stamp = next((n.attrs.get('datetime', '') for n in nodes if n.tag == 'time'), '')
        title_node = next((n for n in nodes if 'fincen-news-article__title' in n.attrs.get('class', '').split()), None)
        anchor = next((n for n in descendants(title_node) if n.tag == 'a'), None) if title_node else None
        body = next((n for n in nodes if 'fincen-news-article__body' in n.attrs.get('class', '').split()), None)
        if anchor and stamp:
            item = news_sources.make_item(source, anchor.text(), anchor.attrs.get('href', ''), stamp, body.text() if body else '')
            if item: items.append(item)
    if not items: raise svc.SetupError('No dated FinCEN entries could be parsed.')
    return items

PUBLISHER_ORDER = ['FinCEN','OFAC','OCC','Federal Reserve','FDIC','NCUA','SEC','CFTC']

def _title_key(item):
    # Strip only known issuer lead-ins; preserve names, numbers and substantive wording.
    text=' '.join(re.findall(r'[a-z0-9]+',item.get('title','').casefold()))
    prefixes=('notification ', 'bank secrecy act anti money laundering ',
              'suspicious activity reporting ', 'fincen agencies issue ', 'fincen issues ')
    changed=True
    while changed:
        changed=False
        for prefix in prefixes:
            if text.startswith(prefix):text=text[len(prefix):];changed=True;break
    return text

def _similar(a,b):
    # Title overlap alone can collapse different enforcement cases. Use exact normalized
    # titles, nearby dates and official issuers; uncertain near-matches stay separate.
    if a['publisher']==b['publisher']:return False
    if any(i.get('source_type','official')!='official' for i in (a,b)):return False
    days=abs((datetime.strptime(a['published_date'],'%Y-%m-%d')-datetime.strptime(b['published_date'],'%Y-%m-%d')).days)
    key=_title_key(a)
    return days<=3 and len(key.split())>=4 and key==_title_key(b)

def publishers_for(item):
    return {item['publisher'],*(row['publisher'] for row in item.get('also_published_by',[]))}

def group_related(items):
    """Group confidently matching cross-agency releases, retaining every original link.

    Primary publisher order is a display preference, not a judgment of legal authority.
    Uncertain title variants and repeated releases from the same publisher remain separate.
    """
    def rank(i):return PUBLISHER_ORDER.index(i['publisher']) if i['publisher'] in PUBLISHER_ORDER else len(PUBLISHER_ORDER)
    groups=[]
    for item in sorted(items,key=lambda i:(rank(i),i['published_date'],i['id'])):
        home=next((g for g in groups if item['publisher'] not in publishers_for(g) and _similar(g,item)),None)
        if home is None:groups.append({**item,'also_published_by':[],'categories':list(item.get('categories',[]))})
        else:
            home['also_published_by'].append({k:item[k] for k in ('id','publisher','url','title','published_date')})
            home['categories']=sorted(set(home['categories'])|set(item.get('categories',[])))
    return sorted(groups,key=lambda x:(x['published_date'],x['id']),reverse=True)

def _load(root=ROOT):
    """Saved stories, validated, one per publisher listing (no grouping)."""
    candidates = []
    for path in (root/'data/news_archive.json', root/'.runtime/snapshot.json'):
        try:
            value = json.loads(path.read_text())
            if isinstance(value.get('items'), list): candidates.append(value)
        except (OSError, ValueError, TypeError): pass
    if not candidates: return {'items': [], 'sources': [], 'fetched_at': None}
    value = max(candidates, key=lambda x: x.get('fetched_at') or '')
    items = []
    for item in value['items']:
        try:
            owner = news_sources.agency_for_url(item['url'])
            if owner['publisher'] != item['publisher']: continue
            stamp = datetime.strptime(item['published_date'], '%Y-%m-%d').date()
            if not datetime.now(timezone.utc).date()-timedelta(days=730) <= stamp <= datetime.now(timezone.utc).date(): continue
            if not item.get('title'): continue
            items.append({**item, 'source_type': owner.get('source_type', item.get('source_type', 'official'))})
        except (KeyError, ValueError, svc.SetupError): continue
    return {**value, 'items': sorted(items, key=lambda x: (x['published_date'], x['id']), reverse=True)}

def snapshot(root=ROOT):
    """Prefer the most recent saved snapshot; never label an old archive live. Duplicate cross-agency stories are grouped."""
    value = _load(root)
    return {**value, 'items': group_related(value['items'])}

REFRESH_COOLDOWN = 300  # seconds between real source checks, shared by all visitors
_LAST_REFRESH = {}

def refresh(root=ROOT, fetch=fetch_html, cooldown=None, clock=time.monotonic):
    """Merge newly captured metadata; failures remain visible per publisher.

    Real source checks are limited to one per cooldown period for the whole app, so repeated clicks
    cannot hammer the agencies' sites. Within the period, visitors see the latest saved listings."""
    cooldown = REFRESH_COOLDOWN if cooldown is None else cooldown
    if not LOCK.acquire(blocking=False):
        return {**snapshot(root), 'refresh_error':'A source check is already running. Showing saved listings; try again shortly.'}
    try:
        last = _LAST_REFRESH.get(str(Path(root).resolve()))
        if last is not None and clock() - last < cooldown:
            wait = max(1, math.ceil((cooldown - (clock() - last)) / 60))
            return {**snapshot(root), 'refresh_error': f'A source check was requested recently. Showing the latest saved listings; try again in about {wait} minute(s).'}
        _LAST_REFRESH[str(Path(root).resolve())] = clock()
        try:
            fresh = news_sources.collect_news(root, fetch, parse_listing, force=True)
        except svc.SetupError as exc:
            return {**snapshot(root), 'refresh_error': str(exc)}
        by_id = {item['id']: item for item in _load(root)['items']}
        by_id.update({item['id']: item for item in fresh['items']})
        raw = sorted(by_id.values(), key=lambda x: (x['published_date'], x['id']), reverse=True)[:2000]
        result = {**fresh, 'items': raw}
        path = root/'.runtime/snapshot.json'; path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(uuid.uuid4().hex+'.tmp')
        temp.write_text(json.dumps(result, ensure_ascii=False)); temp.replace(path)
        return {**result, 'items': group_related(raw)}
    finally:
        LOCK.release()

def filtered(items, category='All', publisher='All', query='', start=None, end=None):
    words = query.casefold().split()
    return [i for i in items
        if (category == 'All' or category in i.get('categories', []))
        and (publisher == 'All' or publisher in publishers_for(i))
        and (start is None or i['published_date'] >= str(start))
        and (end is None or i['published_date'] <= str(end))
        and all(w in (i.get('title', '')+' '+i.get('description', '')).casefold() for w in words)]

if __name__ == '__main__':
    result = refresh()
    print(json.dumps({'items': len(result['items']), 'fetched_at': result.get('fetched_at'), 'error': result.get('refresh_error'), 'sources': result.get('sources', [])}, indent=2))
