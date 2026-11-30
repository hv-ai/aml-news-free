"""Behavioral regressions found while reviewing the supplied hardening patch."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import news_backend as n
import news_briefs as b
from news_errors import SetupError
from test_briefs import EVIDENCE, raw

def item(id='a',publisher='OCC',title='Joint statement on reporting policy for service disruption',**extra):
    return dict(id=id,publisher=publisher,title=title,published_date='2026-11-20',url='https://example.test/'+id,categories=['aml'],**extra)
class GroupReview(unittest.TestCase):
    def test_different_banks_not_merged(self):
        title='Consent order against Alpha Bank for anti money laundering deficiencies'
        self.assertEqual(len(n.group_related([item(title=title),item('b','FDIC',title.replace('Alpha','Beta'))])),2)
    def test_different_short_numbers_not_merged(self):
        title='Agencies announce reporting relief for sector 7 institutions'
        self.assertEqual(len(n.group_related([item(title=title),item('b','FDIC',title.replace('7','76'))])),2)
    def test_secondary_publisher_remains_filterable_and_topics_retained(self):
        secondary=item('b','FDIC');secondary['categories']=['fraud']
        grouped=n.group_related([item(),secondary])
        self.assertEqual(len(n.filtered(grouped,publisher='FDIC')),1)
        self.assertIn('fraud',grouped[0]['categories'])
    def test_one_item_per_publisher_in_group(self):
        grouped=n.group_related([item(),item('b','FDIC'),item('c','FDIC')])
        self.assertEqual(len(grouped),2)
class BudgetReview(unittest.TestCase):
    def context(self,root):
        return patch.multiple(b,snapshot=Mock(return_value={'items':[item()]}),prepare=Mock(return_value=(EVIDENCE,[],0)),CALL_TIMES=[])
    def test_queue_timeout_does_not_charge_call_budget(self):
        sem=Mock();sem.acquire.return_value=False
        with tempfile.TemporaryDirectory() as folder,self.context(Path(folder)),patch.object(b,'GENERATING',sem):
            with self.assertRaises(SetupError):b.brief('a','aml','key',root=Path(folder))
            self.assertEqual(b.CALL_TIMES,[])
    def test_failed_provider_call_counts_toward_visit_budget(self):
        charged=[]
        with tempfile.TemporaryDirectory() as folder,self.context(Path(folder)):
            def fail(*_):raise SetupError('Provider quota exhausted')
            with self.assertRaises(SetupError):b.brief('a','aml','key',root=Path(folder),generate=fail,on_new_call=lambda:charged.append(1))
        self.assertEqual(charged,[1])
    def test_cached_brief_opens_when_source_offline_and_visit_exhausted(self):
        with tempfile.TemporaryDirectory() as folder,self.context(Path(folder)):
            root=Path(folder);b.brief('a','aml','key',root=root,generate=lambda *_:raw())
            with patch.object(b,'prepare',side_effect=SetupError('Publisher offline')):
                hit=b.brief('a','aml','key',root=root,allow_new=False,generate=lambda *_:self.fail('Cached brief called model'))
                self.assertTrue(hit['cached'])
    def test_digest_locks_released_after_unique_requests(self):
        with tempfile.TemporaryDirectory() as folder,self.context(Path(folder)):
            b.brief('a','aml','key',root=Path(folder),generate=lambda *_:raw())
        self.assertEqual(len(b._DIGEST_LOCKS),0)
class NumberReview(unittest.TestCase):
    def test_leading_dot_decimal_checked(self):
        value=raw();value['implications'][0]['text']+=' The loss could be .7 percent.'
        with self.assertRaises(ValueError):b.validate(value,EVIDENCE)
    def test_negative_and_exponent_not_equated_to_positive(self):
        ev=[{**EVIDENCE[0],'text':EVIDENCE[0]['text']+' The change is 7.'}]
        for number in ['-7','7e9']:
            value=raw();value['implications'][0]['text']+=' The loss could be '+number+' percent.'
            with self.assertRaises(ValueError):b.validate(value,ev)

class ConcurrentReview(unittest.TestCase):
    def test_independent_fetches_run_together_and_only_two_ai_calls_overlap(self):
        from concurrent.futures import ThreadPoolExecutor
        items=[item(str(i)) for i in range(3)]
        readers=threading.Barrier(3)
        both_started=threading.Event();release=threading.Event();guard=threading.Lock()
        active=0;peak=0
        def prepare(*_):
            readers.wait(timeout=4)
            return EVIDENCE,[],0
        def generate(*_):
            nonlocal active,peak
            with guard:
                active+=1;peak=max(peak,active)
                if active==2:both_started.set()
            try:
                if not release.wait(timeout=5):raise AssertionError('Parallel test timed out')
                return raw()
            finally:
                with guard:active-=1
        with tempfile.TemporaryDirectory() as folder,patch.object(b,'snapshot',return_value={'items':items}),patch.object(b,'prepare',side_effect=prepare),patch.object(b,'CALL_TIMES',[]),patch.object(b,'GENERATING',threading.BoundedSemaphore(2)):
            with ThreadPoolExecutor(max_workers=3) as pool:
                futures=[pool.submit(b.brief,i['id'],'aml','key',root=Path(folder),generate=generate) for i in items]
                try:self.assertTrue(both_started.wait(timeout=4),'Independent source fetches or AI calls were serialized')
                finally:release.set()
                results=[f.result(timeout=5) for f in futures]
            self.assertEqual(peak,2);self.assertEqual(len(results),3);self.assertEqual(len(b.CALL_TIMES),3)
    def test_refresh_in_progress_returns_saved_data_without_waiting(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(n,'snapshot',return_value={'items':[]}),patch.object(n.news_sources,'collect_news') as collect:
            n.LOCK.acquire()
            try:result=n.refresh(Path(folder))
            finally:n.LOCK.release()
            self.assertIn('already running',result['refresh_error']);collect.assert_not_called()
    def test_refresh_failed_attempt_has_truthful_cooldown_notice(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(n,'snapshot',return_value={'items':[]}),patch.object(n.news_sources,'collect_news',side_effect=SetupError('Offline')) as collect:
            n.refresh(Path(folder),clock=lambda:100)
            result=n.refresh(Path(folder),clock=lambda:339.5)
            self.assertIn('requested',result['refresh_error']);self.assertIn('2 minute',result['refresh_error']);self.assertEqual(collect.call_count,1)
    def test_failed_provider_releases_slot_for_next_request(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(b,'snapshot',return_value={'items':[item()]}),patch.object(b,'prepare',return_value=(EVIDENCE,[],0)),patch.object(b,'CALL_TIMES',[]),patch.object(b,'GENERATING',threading.BoundedSemaphore(1)):
            def fail(*_):raise SetupError('AI request failed')
            with self.assertRaises(SetupError):b.brief('a','aml','key',root=Path(folder),generate=fail)
            result=b.brief('a','aml','key',root=Path(folder),generate=lambda *_:raw())
            self.assertEqual(result['status'],'supported')

class RejectionDiagnosticsReview(unittest.TestCase):
    def test_pdf_split_date_year_accepted_without_joining_arbitrary_numbers(self):
        ev=[{**EVIDENCE[0],'text':'The annual adjustment is based on CPI-W as of June 1, 202 6.','chunk_id':'NEWS:D1:P1:C1'}]
        value=raw();value['document_insights']=[{'text':'The linked document bases the adjustment on the CPI-W as of June 1, 2026.','evidence':['NEWS:D1:P1:C1']}]
        b.validate(value,EVIDENCE+ev)
        self.assertNotIn('76',b.numbers_in('The counts are 7 6.',pdf_date_spacing=True))
        self.assertNotIn('2026',b.numbers_in('The counts are 202 6.',pdf_date_spacing=True))
    def test_schema_restricts_real_ids_and_keeps_pdf_and_fact_refs_separate(self):
        schema=b.schema_for({'evidence':[{'id':'NEWS:P1'},{'id':'NEWS:D1:P1:C1'}]})
        self.assertIn('NEWS:P1',schema['properties']['executive_summary']['properties']['evidence']['items']['enum'])
        self.assertEqual(schema['properties']['document_insights']['items']['properties']['evidence']['items']['enum'],['NEWS:D1:P1:C1'])
        self.assertNotIn('enum',b.ROW['properties']['evidence']['items'])
        self.assertEqual(b.schema_for({'evidence':[{'id':'NEWS:P1'}]})['properties']['document_insights']['maxItems'],0)
    def test_rejection_names_section_without_generated_text_or_key(self):
        bad=raw();bad['implications'][0]['text']+=' The impact is 999 percent.'
        with tempfile.TemporaryDirectory() as folder,patch.object(b,'snapshot',return_value={'items':[item()]}),patch.object(b,'prepare',return_value=(EVIDENCE,[],0)),patch.object(b,'CALL_TIMES',[]):
            with self.assertRaises(SetupError) as caught:b.brief('a','aml','private-key',root=Path(folder),generate=lambda *_:bad)
            message=str(caught.exception)
            self.assertIn('Why it matters',message);self.assertIn('number was absent',message)
            self.assertNotIn('999',message);self.assertNotIn('private-key',message)
            self.assertFalse((Path(folder)/'.runtime/briefs').exists())

if __name__=='__main__':unittest.main()
