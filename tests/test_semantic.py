"""Exercise the worker and editor with deterministic Ollama response fixtures."""
from copy import deepcopy
from pathlib import Path
import json, tempfile, threading, time, unittest
from unittest.mock import patch
from io import BytesIO
from docx import Document
import pymupdf
import jsonschema
import app
from models import validate,ROOT
from logic import DEFAULT
import local_llm

MODEL='qwen2.5:7b'
ANSWER='У взрослых с подозрением на железодефицитную анемию необходимо определить концентрацию ферритина в сыворотке крови.'
def row(text=ANSWER, quote=ANSWER):
    return dict(text=text, quote=quote, section='2', kind='recommendation',
                direction='positive', age='Взрослые', population='Взрослые с подозрением на ЖДА',
                action='Определение ферритина', outcome=None, conditions=None, dosage=None,
                timing=None, thresholds=None, limitations=None)
def response(*rows):
    return dict(done=True,done_reason='stop',prompt_eval_count=428,eval_count=108,
                message=dict(role='assistant',content=json.dumps(dict(cards=rows),ensure_ascii=False)))

class Semantic(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        for x in (patch.object(app,'DATA',Path(t.name)),patch.object(app,'current_job',None),
                  patch('local_llm.installed',return_value={MODEL:'digest'})):
            x.start()
            self.addCleanup(x.stop)
        self.d=app.load()[0]
        self.selection=app.Selection(model=MODEL,project_id=self.d['project']['id'])
    def wait(self):
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            j=app.llm_job()
            if j and j['status']!='running':
                return j
            time.sleep(.02)
        self.fail('worker not finished')
    def trial(self,*cards):
        with patch('local_llm._post',return_value=response(*cards)) as request:
            app.llm_demo(self.selection)
            job=self.wait()
            self.assertEqual(request.call_count,1)
            return job
    def test_semantic_bridge_replay_and_export(self):
        j=self.trial(row())
        self.assertEqual((j['added'],j['total'],j['status']),(1,1,'completed'))
        self.assertEqual(j['skipped_pages'],[])
        d,auto=app.load()
        self.assertNotEqual(d['project']['id'],self.d['project']['id'])
        self.assertEqual(d['llm_runs'][0]['input_tokens'],428)
        self.assertEqual(d,auto)
        c=d['evidence_cards'][0]
        self.assertEqual(c['status'],'pending')
        parts=c['source_spans']
        self.assertEqual([s['page'] for s in parts],[1,2])
        for part in parts:
            self.assertIn(part['quote'],app.page_data(d,c['document_id'],part['page']))
        doc=Document(BytesIO(app.api_export('docx').body))
        body='\n'.join(p.text for p in doc.paragraphs)
        self.assertIn('Фрагмент 2 из 2',body)
        self.assertIn('Ollama · '+MODEL,body)
        f=app.DATA/'audit'/(j['id']+'.jsonl')
        line=json.loads(f.read_text(encoding='utf8').splitlines()[1])
        self.assertEqual(json.loads(line['response'])['cards'][0]['quote'],ANSWER)
        self.assertEqual(line['card_ids'],[c['id']])
        r=d['recommendations'][0]
        app.change('edit',dict(id=r['id'],statement='Правка редактора. '+r['statement']))
        with patch('local_llm._post',return_value=response(row())):
            app.llm_start(app.PageRange(project_id=d['project']['id'],model=MODEL,document_id=c['document_id'],first=1,last=2))
            rerun=self.wait()
        self.assertEqual((rerun['duplicates'],rerun['added']),(1,0))
        app.change('reprocess',dict(id=c['document_id']))
        project,raw=app.load()
        self.assertTrue(project['recommendations'][0]['statement'].startswith('Правка'))
        self.assertEqual(raw['recommendations'][0]['statement'],ANSWER)
        self.assertEqual(len(project['evidence_cards']),1)
        self.assertEqual(project['processing_report']['input_tokens'],856)
        schema=app.read(ROOT/'schema.json')
        jsonschema.Draft202012Validator(schema).validate(project)
        self.assertEqual(app.change('open',dict(id=self.d['project']['id']))['recommendations'],self.d['recommendations'])
    def test_invalid_rows_quarantined(self):
        j=self.trial(row(),row(quote='Неподтверждённое утверждение в другой статье.'),row(text='English only'))
        self.assertEqual((j['added'],j['rejected'],j['status']),(1,2,'partial'))
        self.assertEqual(len(app.load()[0]['evidence_cards']),1)
        self.assertNotIn('Неподтверждённое',app.api_export('txt').body.decode())
    def test_reject_invalid_spans(self):
        self.trial(row())
        for field,val in [('page',3),('quote','не найдено')]:
            d=app.load()[0]
            d['evidence_cards'][0]['source_spans'][1][field]=val
            with self.assertRaises(ValueError):validate(d)
    def test_block_approval_wrong_number(self):
        self.trial(row(text=ANSWER+' Срок 50 дней.'))
        r=app.load()[0]['recommendations'][0]
        self.assertTrue(r['issues'])
        with self.assertRaisesRegex(ValueError,'Нельзя подтвердить'):
            app.change('edit',dict(id=r['id'],status='approved'))
    def test_deceptive_literal_quote_requires_manual_review(self):
        self.trial(row(quote="Учебный пример. Синтетический текст для отладки.")|{"age":"null"})
        c=app.load()[0]['evidence_cards'][0]
        self.assertTrue(c['quote_found'])
        self.assertIsNone(c['age'])
        self.assertTrue(any("общих основ" in s for s in c['issues']))

    def test_selected_excerpt_must_exist_and_not_send_neighbours(self):
        doc=self.d['documents'][0]
        page=app.page_data(self.d,doc['id'],1)
        quote=page[page.index("Age, sex, Hb concentration"):page.index(" It follows that the cancer risk")]
        params=dict(model=MODEL,project_id=self.selection.project_id,document_id=doc['id'],first=1,last=1)
        with self.assertRaises(ValueError):
            app.llm_start(app.PageRange(**params,excerpt="Такой цитаты нет в документе."))
        with patch('local_llm._post',return_value=response()) as post:
            app.llm_start(app.PageRange(**params,excerpt=quote))
            job=self.wait()
            self.assertEqual(job['status'],'completed')
            self.assertEqual(job['excerpt'],quote)
            self.assertEqual(json.loads(post.call_args.args[0]['messages'][1]['content'])['page'],quote)
        self.assertEqual(app.load()[0]['expert_edits'],self.d['expert_edits'])

    def test_open_real_recording_as_copy(self):
        before=deepcopy(self.d)
        demo=app.change('recording',dict(name='demo_live'))
        self.assertEqual(demo['llm_runs'][-1]['model'],MODEL)
        self.assertEqual(demo['llm_runs'][-1]['status'],'completed')
        self.assertEqual(len(demo['evidence_cards'][0]['source_spans']),2)
        app.change('open',dict(id=before['project']['id']))
        self.assertEqual(app.load()[0],before)

    def test_recorded_publications_and_audit(self):
        for name, cards, added, rejected in [('article_live',2,0,4),('bsg_live',17,1,0)]:
            loaded=app.change('recording',dict(name=name))
            saved=app.load()[0]
            validate(saved)
            jsonschema.validate(saved,json.loads((ROOT/'schema.json').read_text(encoding='utf-8')))
            run=loaded['llm_runs'][-1]
            self.assertEqual(run['project_id'],loaded['project']['id'])
            self.assertEqual((len(loaded['evidence_cards']),run['added'],run['rejected']),(cards,added,rejected))
            log=ROOT/'examples'/'llm'/(run['id']+'.jsonl')
            records=[json.loads(r) for r in log.read_text(encoding='utf-8').splitlines()]
            self.assertEqual(records[-1]['job']['card_ids'],run['card_ids'])
            if added:
                self.assertEqual(run['excerpt'],loaded['evidence_cards'][-1]['quote'])
                self.assertEqual(loaded['evidence_cards'][-1]['status'],'pending')
            else:
                self.assertEqual(run['status'],'partial')

    def test_bad_model_or_scope(self):
        with self.assertRaises(ValueError):
            app.llm_demo(app.Selection(model='other',project_id=self.selection.project_id))
        with self.assertRaises(ValueError):
            app.llm_start(app.PageRange(project_id=self.selection.project_id,
                document_id=self.d['documents'][0]['id'],first=1,last=101,model=MODEL))
        self.assertEqual(app.load()[0],self.d)
    def test_busy_guard_and_cancel_after_current_fragment(self):
        started,release=threading.Event(),threading.Event()
        def delay(x):
            started.set()
            release.wait(5)
            return response()
        with patch('local_llm._post',side_effect=delay):
            j=app.llm_start(app.PageRange(project_id=self.selection.project_id,
                 document_id=self.d['documents'][0]['id'],first=1,last=2,model=MODEL))
            try:
                self.assertTrue(started.wait(5))
                with self.assertRaises(ValueError):app.change('demo',{})
                with self.assertRaises(ValueError):app.llm_demo(self.selection)
                app.llm_cancel({'id':j['id']})
            finally:release.set()
            j=self.wait()
        self.assertEqual((j['requests'],j['done'],j['status']),(1,1,'cancelled'))
        self.assertTrue(j['skipped_pages'])
        self.assertEqual(self.d['expert_edits'],app.load()[0]['expert_edits'])
    def test_transport_error_not_counted_as_empty(self):
        with patch('local_llm._post',side_effect=ValueError('Нет ответа Ollama')):
            app.llm_demo(self.selection)
            j=self.wait()
        self.assertEqual((j['status'],j['failed_chunks'],j['skipped_pages']),('failed',[1],[1,2]))
        self.assertEqual(app.load()[0]['processing_report']['requests'],1)
    def test_empty_success(self):
        j=self.trial()
        self.assertEqual((j['status'],j['added'],j['failed_chunks']),('completed',0,[]))
    def test_uninterrupted_data_after_restart(self):
        self.trial(row())
        d,a=app.load()
        for obj in [d,a]:
            obj['llm_runs'][0]['status']='running'
        app.persist(d,a)
        app.current_job=None
        recovered=app.load()[0]
        self.assertEqual(recovered['llm_runs'][0]['status'],'partial')
        self.assertEqual(recovered['evidence_cards'],d['evidence_cards'])

class Discovery(unittest.TestCase):
    @patch('local_llm.http.client.HTTPConnection')
    def test_remote_or_cloud_excluded(self,conn):
        resp=conn.return_value.getresponse.return_value
        resp.status=200
        resp.read.return_value=json.dumps({'models':[{'name':name,'size':100,'digest':'abc'} for name in
            ('qwen2.5:7b','x:cloud','https://other')]+[{'name':'y','size':100,'remote_host':'cloud'}]}).encode()
        self.assertEqual(local_llm.installed(),{MODEL:'abc'})
