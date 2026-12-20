"""Regression cases for projections, eligibility and opt-in transports. No network."""
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
from chunks import make_chunks
from evaluate import experiment, score
from extract import card, extract, verify
from knowledge import project_kr
from logic import add_card, biblio, edit, make_project
import llm_jobs
from models import validate, ROOT
import providers


TEXT='Рекомендуется проверить запись в учебном бланке.'
MODEL='api:fixture'
ENV={'FERRITIN_API_URL':'https://example.invalid/v1/chat/completions',
     'FERRITIN_API_MODEL':'fixture','FERRITIN_API_KEY':'unit-test-placeholder'}


def source():
    d=make_project()
    doc=biblio(b'fixture','demo.pdf')
    doc.update(title='Учебный бланк',pages=1,processed_pages=[1],status='ok')
    d['documents'].append(doc)
    return d,doc


def claim():
    return card(TEXT,TEXT,'Сверка записи','Проверка',section='2',population='Учебная группа')


def reviewed():
    d,doc=source()
    r=add_card(d,doc,1,claim(),TEXT)
    c=d['evidence_cards'][0]
    c['knowledge'].update(study_design='expert_opinion',udd_source=5,kr_section='2.3')
    edit(d,dict(id=r['id'],status='approved',udd=5,uur='C',comment='Только проверка структуры.'))
    return d,r,c


class Checklist(unittest.TestCase):
    def test_windows_and_duplicate_penalty(self):
        exp=experiment()
        self.assertEqual(exp['page_only']['fn'],3)
        self.assertEqual(exp['with_windows']['tp'],6)
        self.assertEqual(exp['with_windows']['fp'],0)
        self.assertEqual(score(['a'],['a','a'])['fp'],1)

    def test_both_projections(self):
        d,r,c=reviewed()
        self.assertEqual(r['provenance'],d['expert_edits'][-1]['after']['provenance'])
        self.assertEqual(project_kr(d)['flat'][0]['is_quality_criterion'],False)
        edit(d,dict(id=r['id'],criterion='Выполнена сверка.',criterion_status='approved'))
        view=project_kr(validate(d))
        self.assertEqual(view['flat'][0]['criterion_text'],'Выполнена сверка.')
        self.assertEqual(view['kr']['recommendation_theses'][0]['evidence_refs'],[c['id']])
        c['knowledge']['udd_source']=None
        view=project_kr(d)
        self.assertEqual(view['kr']['recommendation_theses'],[])
        self.assertTrue(view['gaps'])
        # Legacy malformed direction must not break opening the project.
        c['direction']='descriptive'
        self.assertTrue(verify(c,TEXT,'Взрослые'))
        self.assertFalse(project_kr(d)['flat'])

    def test_partial_knowledge_and_strict_grade(self):
        d,r,c=reviewed()
        edit(d,dict(id=r['id'],cards=[dict(id=c['id'],knowledge={'udd_source':4})]))
        self.assertEqual(c['knowledge']['subject'],c['action'])
        for bad in (True,'1'):
            r['udd']=bad
            with self.assertRaises(ValueError):validate(d)

    def test_false_claims(self):
        d,r,c=reviewed()
        for field,value in [('predicate','не рекомендуется'),('object','Тест 42'),('kr_section','4')]:
            copy=deepcopy(c)
            copy['knowledge'][field]=value
            self.assertTrue(verify(copy,TEXT,'Взрослые'),field)
        for quote,statement in [('При проверке 10 дней по 5 баллов','При проверке 5 дней по 10 баллов'),
                                ('При проверке -5','При проверке 5'),('Если выбрано, добавить поле','Добавить поле')]:
            bad=card(quote,statement,None,None,direction='conditional',quote_found=True)
            self.assertTrue(verify(bad,statement,'Взрослые'))

    def test_parameters(self):
        a,b=[next(extract(x)) for x in ('Не рекомендовано отмечать ферритин < 20 мкг/л.',
                                        'Рекомендуется не откладывать проверку графы ферритина через 2,5 недели.')]
        self.assertIsNone(a['dosage'])
        self.assertEqual(a['thresholds'],'< 20 мкг/л')
        self.assertEqual(b['timing'],'2,5 недели')
        self.assertEqual((a['direction'],b['direction']),('negative','negative'))

    def test_one_quote_different_endpoints_and_manual_id(self):
        d,doc=source()
        auto=deepcopy(d)
        r=add_card(d,doc,1,card(TEXT,TEXT,None,None,section='2'),TEXT,manual=True)
        self.assertEqual(r['provenance'],'manual')
        job=llm_jobs.new_run(d,doc,1,1,'local','digest')
        pages={1:TEXT}
        for outcome in ['Первое поле','Второе поле','Второе поле']:
            row=dict(claim(),outcome=outcome)
            llm_jobs.include_pair(d,auto,row,make_chunks(pages)[0],pages,job)
        self.assertEqual((job['added'],job['duplicates']),(2,1))
        for snapshot in (d,auto):
            snapshot['llm_runs'].append(job)
            validate(snapshot)
        self.assertEqual(len(d['evidence_cards']),3)

    @patch.dict(os.environ,ENV)
    @patch('local_llm.installed',return_value={})
    @patch('providers.http.client.HTTPSConnection')
    def test_opt_in_and_transport(self,transport,_installed):
        with self.assertRaisesRegex(ValueError,'Подтвердите'):
            app.begin_analysis(app.Selection(project_id='demo',model=MODEL),example=True)
        transport.assert_not_called()
        answer=transport.return_value.getresponse.return_value
        answer.status=200
        answer.read.return_value=json.dumps(dict(choices=[dict(finish_reason='stop',
            message={'role':'assistant','content':'{"verdict":"partial","reason":"Проверить"}'})],
            usage={'prompt_tokens':21,'completion_tokens':11})).encode()
        stats={}
        self.assertEqual(providers.inspect_claim(claim(),MODEL,stats,judge=True)['verdict'],'partial')
        self.assertEqual(stats,dict(input_tokens=21,output_tokens=11,requests=1))
        args=transport.return_value.request.call_args.args
        self.assertEqual(json.loads(json.loads(args[2])['messages'][1]['content'])['section'],'2')
        self.assertNotIn(ENV['FERRITIN_API_KEY'].encode(),args[2])
        for url in ('http://example.invalid/chat/completions','https://user@example.invalid/chat/completions'):
            with patch.dict(os.environ,{'FERRITIN_API_URL':url}):self.assertIsNone(providers.endpoint())

    @patch('providers.remote')
    def test_separate_judge_accounting_and_editor(self,remote):
        def answer(data):
            return dict(done=True,done_reason='stop',prompt_eval_count=51,eval_count=7,
                        message=dict(role='assistant',content=json.dumps(data,ensure_ascii=False)))
        with tempfile.TemporaryDirectory() as tmp:
            src=ROOT/'examples'/'implicit_ru.pdf'
            d=make_project()
            doc=app.process(d,src.read_bytes(),src.name)
            pages,_=llm_jobs._prepare(d,src,dict(document_id=doc['id'],first=1,last=2,max_chars=2400,overlap=300))
            quote=' '.join(pages.values())
            row=claim()
            row.pop('rule')
            row.update(quote=quote,text=quote,section='1')
            remote.side_effect=[answer({'cards':[row]}),answer(dict(section='2',reason='По цели')),
                                answer(dict(verdict='partial',reason='Уточнить контекст'))]
            job=llm_jobs.new_run(d,doc,1,2,MODEL,'stub')
            job.update(strategy='separate',judge=MODEL,provider='api',cost_known=False,cost_usd=None)
            llm_jobs.run(d,deepcopy(d),src,job,Path(tmp),lambda *args:None,lambda:False)
            self.assertEqual((job['requests'],job['flagged'],job['input_tokens']),(3,1,153))
            self.assertEqual(job['usage'][0]['output_tokens'],21)
            self.assertIsNone(d['processing_report']['cost_usd'])
            c=d['evidence_cards'][0]
            self.assertEqual(c['section'],'2')
            self.assertEqual(c['review']['verdict'],'partial')
            r=d['recommendations'][0]
            with self.assertRaises(ValueError):edit(deepcopy(d),dict(id=r['id'],status='approved'))
            with self.assertRaises(ValueError):
                edit(d,dict(id=r['id'],dismiss_reviews=[c['id']],cards=[{'id':c['id']}]))
            edit(d,dict(id=r['id'],comment='Проверено вручную',dismiss_reviews=[c['id']],cards=[{'id':c['id']}]))
            self.assertNotIn('review',c)
            self.assertIn('review',d['expert_edits'][-1]['before']['cards'][0])
