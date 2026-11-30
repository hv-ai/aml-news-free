import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import news_backend as backend
import news_sources as sources
import risk_news
from news_errors import SetupError

XML='''<rss><channel><item><title>CFTC AML monitoring action</title><link>https://www.cftc.gov/PressRoom/PressReleases/9000-26</link><pubDate>Thu, 01 Oct 2026 12:00:00 GMT</pubDate><description>Bank Secrecy Act enforcement.</description></item></channel></rss>'''
class NewsTests(unittest.TestCase):
    def source(self,name): return next(s for s in sources.SOURCES if s['publisher']==name)
    def test_spoofed_or_unapproved_urls_rejected(self):
        for url in ['http://www.cftc.gov/PressRoom/PressReleases/9000-26','https://www.cftc.gov.evil.test/PressRoom/PressReleases/9000-26','https://www.cftc.gov@evil.test/PressRoom/PressReleases/9000-26','https://www.cftc.gov/PressRoom/PressReleases/9000-26?q=1']:
            with self.assertRaises(SetupError):sources.agency_for_url(url)
    def test_category_overlap(self):
        self.assertEqual(risk_news.categories({'title':'Money laundering and identity theft fraud'},sources.AML_TERMS),['aml','fraud'])
    def test_rss_publisher_date_and_category(self):
        item=sources.parse_rss(XML,self.source('CFTC'))[0]
        self.assertEqual(item['published_date'],'2026-10-01');self.assertEqual(item['categories'],['aml']);self.assertEqual(item['publisher'],'CFTC')
    def test_entity_bomb_rejected(self):
        with self.assertRaises(SetupError):sources.parse_rss('<!DOCTYPE rss><rss/>',self.source('CFTC'))
    def test_future_entry_rejected(self):
        self.assertIsNone(sources.make_item(self.source('CFTC'),'AML action','https://www.cftc.gov/PressRoom/PressReleases/9000-26','2099-01-01'))
    def test_failure_preserves_archive_and_does_not_claim_refresh(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'data').mkdir();saved=backend.snapshot();(root/'data/news_archive.json').write_text(json.dumps(saved))
            with patch.object(sources,'SOURCES',[self.source('CFTC')]):
                expected=backend.snapshot(root)
                result=backend.refresh(root,fetch=lambda _:(_ for _ in ()).throw(SetupError('offline')))
            self.assertIn('refresh_error',result);self.assertEqual(result['fetched_at'],saved['fetched_at']);self.assertEqual(len(result['items']),len(expected['items']))
    def test_partial_refresh_keeps_other_source_status(self):
        with tempfile.TemporaryDirectory() as d,patch.object(sources,'SOURCES',[self.source('SEC'),self.source('CFTC')]):
            def fetch(url):
                if 'sec.gov' in url:raise SetupError('Offline')
                return XML
            result=backend.refresh(Path(d),fetch)
            self.assertEqual([x['state'] for x in result['sources']],['unavailable','fresh']);self.assertEqual(len(result['items']),1)
    def test_refresh_is_throttled_for_everyone(self):
        with tempfile.TemporaryDirectory() as d,patch.object(sources,'SOURCES',[self.source('CFTC')]):
            calls=[];now=[1000.0]
            def fetch(url):calls.append(url);return XML
            first=backend.refresh(Path(d),fetch,cooldown=300,clock=lambda:now[0]);n=len(calls)
            self.assertGreater(n,0);self.assertNotIn('refresh_error',first)
            now[0]+=60;again=backend.refresh(Path(d),fetch,cooldown=300,clock=lambda:now[0])
            self.assertEqual(len(calls),n);self.assertIn('refresh_error',again);self.assertIn('minute',again['refresh_error'])
            now[0]+=300;backend.refresh(Path(d),fetch,cooldown=300,clock=lambda:now[0]);self.assertGreater(len(calls),n)
    def test_same_story_from_several_agencies_is_grouped_once(self):
        def item(pub,title,date,i):return {'id':i,'publisher':pub,'title':title,'published_date':date,'url':'https://x/'+i}
        items=[item('NCUA','Joint Statement of Supervisory Policy for Bank Secrecy Act Reporting in Response to a Service Disruption','2026-11-25','n'),
               item('OCC','Notification: Joint Statement of Supervisory Policy for Bank Secrecy Act Reporting in Response to a Service Disruption','2026-11-25','o'),
               item('FDIC','Joint Statement of Supervisory Policy for Bank Secrecy Act Reporting in Response to a Service Disruption','2026-11-25','f')]
        grouped=backend.group_related(items)
        self.assertEqual(len(grouped),1);self.assertEqual(grouped[0]['publisher'],'OCC')
        self.assertEqual(sorted(o['publisher'] for o in grouped[0]['also_published_by']),['FDIC','NCUA'])
    def test_repeat_releases_from_one_publisher_or_different_weeks_stay_separate(self):
        def item(pub,title,date,i):return {'id':i,'publisher':pub,'title':title,'published_date':date,'url':'https://x/'+i}
        same=[item('OFAC','Iran-related Designations','2026-11-23','a'),item('OFAC','Iran-related Designations','2026-11-20','b')]
        self.assertEqual(len(backend.group_related(same)),2)
        later=[item('FDIC','Joint Statement on Suspicious Activity Report Confidentiality Considerations','2026-09-02','a'),item('OCC','Joint Statement on Suspicious Activity Report Confidentiality Considerations','2026-10-20','b')]
        self.assertEqual(len(backend.group_related(later)),2)
    def test_filters(self):
        item=sources.parse_rss(XML,self.source('CFTC'))[0]
        self.assertEqual(len(backend.filtered([item],category='aml',query='monitoring',start='2026-10-01',end='2026-10-02')),1)
        self.assertEqual(backend.filtered([item],category='credit'),[])
        self.assertEqual(backend.filtered([item],start='2026-10-02'),[])
    def test_no_undated_story(self):
        html='<article><a href="https://www.cftc.gov/PressRoom/PressReleases/9000-26">CFTC AML monitoring action</a></article>'
        with self.assertRaises(SetupError):risk_news.parse_html(html,self.source('CFTC'),sources.make_item)
    def test_no_provider_dependency(self):
        for module in (backend,sources,risk_news):
            self.assertNotIn('assistant_service',Path(module.__file__).read_text())
    def test_fincen_parser(self):
        html='<div class="fincen-news-article__content"><time datetime="2026-10-01"></time><div class="fincen-news-article__title"><a href="/news/news-releases/test-alert">AML update</a></div><div class="fincen-news-article__body">Public alert</div></div>'
        self.assertEqual(backend.parse_listing(html)[0]['publisher'],'FinCEN')
    def test_fincen_minified_unquoted_html(self):
        html='<div class=fincen-news-article__content><div class=fincen-news-article__meta><time datetime=2026-10-01T12:00:00Z>10/01/2026</time></div><div class=fincen-news-article__title><a href=/news/news-releases/test-alert>AML monitoring update</a></div><div class=fincen-news-article__body>Public news</div></div>'
        self.assertEqual(backend.parse_listing(html)[0]['published_date'],'2026-10-01')
    def test_archive_entries_have_valid_publishers(self):
        data=backend.snapshot();self.assertGreater(len(data['items']),0)
        self.assertTrue(all(sources.agency_for_url(i['url'])['publisher']==i['publisher'] for i in data['items']))
if __name__=='__main__': unittest.main()
