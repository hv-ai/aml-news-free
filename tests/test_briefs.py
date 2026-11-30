import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import news_briefs as b
from article_reader import article_text
from news_errors import SetupError
TEXT='The agency issued a proposed rule in November 2026 affecting only covered credit unions. Comments are due in December 2026. This proposal does not establish a final requirement.'
EVIDENCE=[{'chunk_id':'NEWS:P1','text':TEXT,'url':'https://ncua.gov/news/press-releases/2026/test','title':'Proposed rule','locator':'Announcement paragraph 1'}, {'chunk_id':'NEWS:D1:P2:C1','text':'The report covers 14 institutions during 2025 and excludes commercial banks.','url':'https://ncua.gov/report.pdf','title':'Report','locator':'PDF page 2','pdf_page':2}]
def raw():
    return {'status':'supported','summary':'Proposed rule','executive_summary':{'text':'The agency issued a proposed rule affecting only covered credit unions. It is not a final requirement.','evidence':['NEWS:P1']}, 'claims':[{'text':'Comments on the proposed rule are due in December 2026. The announcement limits the proposal to covered credit unions.','evidence':['NEWS:P1']}], 'implications':[{'text':'If finalized, the proposal could affect covered credit unions; applicability to banks is not established by this announcement.','evidence':['NEWS:P1']}], 'document_insights':[{'text':'The report covers 14 institutions during 2025 and excludes commercial banks.','evidence':['NEWS:D1:P2:C1']}], 'limitations':[]}
class BriefTests(unittest.TestCase):
    def test_original_body_preserves_scope_excludes_navigation(self):
        html='<nav>Ignore navigation</nav><article><div class="field--name-body"><p>'+TEXT+'</p></div></article><footer>Not evidence</footer>'
        self.assertEqual(article_text(html,'FinCEN'),TEXT)
    def test_short_source_refused(self):
        with self.assertRaises(SetupError):article_text('<main>Title only</main>','OFAC')
    def test_quotes_inserted_from_source(self):
        value=raw();value['claims'][0]['quote']='Invented quote'
        self.assertEqual(b.validate(value,EVIDENCE)['claims'][0]['evidence'][0]['quote'],TEXT)
    def test_unknown_citation_rejected(self):
        value=raw();value['implications'][0]['evidence']=['NEWS:invented']
        with self.assertRaises(ValueError):b.validate(value,EVIDENCE)
    def test_pdf_findings_require_pdf_citations(self):
        value=raw();value['document_insights'][0]['evidence']=['NEWS:P1']
        with self.assertRaises(ValueError):b.validate(value,EVIDENCE)
    def test_summary_needs_announcement_citation(self):
        value=raw();value['executive_summary']['evidence']=['NEWS:D1:P2:C1']
        with self.assertRaises(ValueError):b.validate(value,EVIDENCE)
    def test_invented_figure_refused(self):
        value=raw();value['claims'][0]['text']+=' It covers 999 institutions.'
        with self.assertRaises(ValueError):b.validate(value,EVIDENCE)
    def test_invented_number_cannot_hide_inside_a_longer_number(self):
        ev=[{**EVIDENCE[0],'text':'The threshold rises from $73,400 to $76,300 effective January 1, 2027.'}]
        ok={'text':'The threshold rises to $76,300 effective in 2027. It was $73,400 before.','evidence':['NEWS:P1']}
        self.assertEqual(b.numbers_in(ok['text'])-b.numbers_in(ev[0]['text']),set())
        for fake in ('It affects 7 lenders.','It affects 76 lenders.','The change is 3 percent.'):
            value=raw();value['claims'][0]={'text':ok['text']+' '+fake,'evidence':['NEWS:P1']}
            with self.assertRaises(ValueError):b.validate(value,ev)
    def test_invented_figure_in_implications_refused(self):
        value=raw();value['implications'][0]['text']+=' Roughly 40 percent of firms may be affected.'
        with self.assertRaises(ValueError):b.validate(value,EVIDENCE)
    def test_sentence_end_number_still_matches(self):
        ev=[{**EVIDENCE[0],'text':'Comments are due in December 2026, and the rule takes effect in 2027.'}]
        value=raw();value['executive_summary']={'text':'Comments are due in December 2026 and the rule takes effect in 2027.','evidence':['NEWS:P1']}
        value['claims'][0]['evidence']=value['implications'][0]['evidence']=['NEWS:P1']
        value['claims'][0]['text']='Comments are due in December 2026. The proposal applies to covered credit unions only.'
        value['implications'][0]['text']='If finalized in 2027, the rule could affect covered credit unions only.'
        value['document_insights']=[]
        self.assertEqual(b.validate(value,ev)['status'],'supported')
    def test_new_brief_blocked_when_visit_limit_reached_but_cached_still_opens(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);item={'id':'abc','categories':['aml'],'title':'Proposed rule'}
            with patch.object(b,'snapshot',return_value={'items':[item]}),patch.object(b,'prepare',return_value=(EVIDENCE,[],0)),patch.object(b,'CALL_TIMES',[]):
                with self.assertRaises(SetupError):b.brief('abc','aml','k',root=root,generate=lambda *_:raw(),allow_new=False)
                b.brief('abc','aml','k',root=root,generate=lambda *_:raw())
                self.assertTrue(b.brief('abc','aml','k',root=root,generate=lambda *_:1/0,allow_new=False)['cached'])
    def test_identical_requests_share_one_generation(self):
        import threading,time
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);item={'id':'abc','categories':['aml'],'title':'Proposed rule'};calls=[];out=[]
            def generate(*_):calls.append(1);time.sleep(0.3);return raw()
            with patch.object(b,'snapshot',return_value={'items':[item]}),patch.object(b,'prepare',return_value=(EVIDENCE,[],0)),patch.object(b,'CALL_TIMES',[]):
                ts=[threading.Thread(target=lambda:out.append(b.brief('abc','aml','k',root=root,generate=generate))) for _ in range(3)]
                [t.start() for t in ts];[t.join() for t in ts]
            self.assertEqual(len(calls),1);self.assertEqual(len(out),3)
    def test_missing_analysis_refused(self):
        value=raw();value['implications']=[]
        with self.assertRaises(ValueError):b.validate(value,EVIDENCE)
    def test_no_source_fetch_without_key(self):
        with patch.object(b,'snapshot',return_value={'items':[{'id':'abc','categories':['aml']}]}),patch.object(b,'prepare') as prepare:
            with self.assertRaises(SetupError):b.brief('abc','aml','')
            prepare.assert_not_called()
    def test_cache_and_category_separation(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);item={'id':'abc','categories':['aml','fraud','credit'],'title':'Proposed rule'};calls=[]
            def generate(payload,key,model):calls.append(payload);return raw()
            with patch.object(b,'snapshot',return_value={'items':[item]}),patch.object(b,'prepare',return_value=(EVIDENCE,[],0)),patch.object(b,'CALL_TIMES',[]):
                first=b.brief('abc','aml','test-key',root=root,generate=generate)
                second=b.brief('abc','aml','test-key',root=root,generate=generate)
                third=b.brief('abc','credit','test-key',root=root,generate=generate)
                self.assertFalse(first['cached']);self.assertTrue(second['cached']);self.assertEqual(len(calls),2);self.assertEqual(third['category'],'credit');self.assertEqual(calls[1]['selected_risk'],'Credit')
                self.assertNotIn('test-key',''.join(p.read_text() for p in (root/'.runtime/briefs').glob('*.json')))
    def test_pdf_host_spoof_refused(self):
        import regulator_documents as d
        with self.assertRaises(SetupError):d.official_document('https://ncua.gov.evil.test/report.pdf','NCUA')
    def test_failed_validation_not_cached(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(b,'snapshot',return_value={'items':[{'id':'abc','categories':['aml']}]}),patch.object(b,'prepare',return_value=(EVIDENCE,[],0)),patch.object(b,'CALL_TIMES',[]):
            value=raw();value['claims'][0]['evidence']=['FAKE']
            with self.assertRaises(SetupError):b.brief('abc','aml','key',root=Path(folder),generate=lambda *_:value)
            self.assertFalse((Path(folder)/'.runtime/briefs').exists())
class ProviderTests(unittest.TestCase):
    def test_key_in_header_not_url_or_payload(self):
        captured=[]
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,*args):return json.dumps({'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(raw())}]}}]}).encode()
        def open_request(req,timeout):captured.append(req);return Response()
        with patch.object(b.request,'urlopen',side_effect=open_request):
            result=b.gemini_generate({'evidence':[]},'private-test-key',b.DEFAULT_MODEL)
        self.assertEqual(result['status'],'supported')
        self.assertNotIn('private-test-key',captured[0].full_url)
        self.assertNotIn(b'private-test-key',captured[0].data)
        self.assertEqual(captured[0].get_header('X-goog-api-key'),'private-test-key')
    def test_quota_error_no_retry_no_key_leak(self):
        from urllib.error import HTTPError
        with patch.object(b.request,'urlopen',side_effect=HTTPError('hidden',429,'private-test-key',{},None)) as call:
            with self.assertRaises(SetupError) as caught:b.gemini_generate({},'private-test-key',b.DEFAULT_MODEL)
            self.assertNotIn('private-test-key',str(caught.exception));self.assertIn('quota',str(caught.exception));self.assertEqual(call.call_count,1)
    def test_truncated_output_refused(self):
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,*args):return b'{"candidates":[{"finishReason":"MAX_TOKENS"}]}'
        with patch.object(b.request,'urlopen',return_value=Response()):
            with self.assertRaises(SetupError):b.gemini_generate({},'key',b.DEFAULT_MODEL)
if __name__=='__main__':unittest.main()
