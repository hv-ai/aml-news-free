"""Public news metadata only. No model, paid API, or vector service."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from html.parser import HTMLParser
from urllib import request, error, parse
import hashlib
import json
import re
import threading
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

def snapshot(root=ROOT):
    """Prefer the most recent saved snapshot; never label an old archive live."""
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
            items.append(item)
        except (KeyError, ValueError, svc.SetupError): continue
    return {**value, 'items': sorted(items, key=lambda x: (x['published_date'], x['id']), reverse=True)}

def refresh(root=ROOT, fetch=fetch_html):
    """Merge newly captured metadata; failures remain visible per publisher."""
    with LOCK:
        try:
            fresh = news_sources.collect_news(root, fetch, parse_listing, force=True)
        except svc.SetupError as exc:
            return {**snapshot(root), 'refresh_error': str(exc)}
        by_id = {item['id']: item for item in snapshot(root)['items']}
        by_id.update({item['id']: item for item in fresh['items']})
        result = {**fresh, 'items': sorted(by_id.values(), key=lambda x: (x['published_date'], x['id']), reverse=True)[:2000]}
        path = root/'.runtime/snapshot.json'; path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(uuid.uuid4().hex+'.tmp')
        temp.write_text(json.dumps(result, ensure_ascii=False)); temp.replace(path)
        return result

def filtered(items, category='All', publisher='All', query='', start=None, end=None):
    words = query.casefold().split()
    return [i for i in items
        if (category == 'All' or category in i.get('categories', []))
        and (publisher == 'All' or publisher == i.get('publisher'))
        and (start is None or i['published_date'] >= str(start))
        and (end is None or i['published_date'] <= str(end))
        and all(w in (i.get('title', '')+' '+i.get('description', '')).casefold() for w in words)]

if __name__ == '__main__':
    result = refresh()
    print(json.dumps({'items': len(result['items']), 'fetched_at': result.get('fetched_at'), 'error': result.get('refresh_error'), 'sources': result.get('sources', [])}, indent=2))
