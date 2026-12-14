"""Regression tests with known edits, never a clinical reference."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import UploadFile
import app
from claim_metrics import compare_projects, review_template
from evaluate import identifiers, score
from knowledge import migrate
from logic import digest
from models import ROOT


def sample():
    # Use example values only to exercise the comparator. Status is a test fixture.
    d=json.loads((ROOT/'examples'/'automatic.json').read_text(encoding='utf-8'))
    gold=deepcopy(d)
    for item in gold['recommendations'] + gold['evidence_cards']:
        item['status']='approved'
    return gold,d


class Quality(unittest.TestCase):
    def test_controlled_challenge_preserves_source_files(self):
        path=ROOT/'examples'/'automatic.json'
        before=digest(path.read_bytes())
        result=app.demo_evaluation()
        self.assertEqual(result['citations']['found'],19)
        self.assertEqual((result['old_detected'],result['detected'],result['unchanged_flagged']),(0,8,0))
        self.assertEqual(digest(path.read_bytes()),before)
        self.assertIsNone(result['clinical_accuracy'])

    def test_metadata_alone_cannot_establish_a_match(self):
        gold,pred=sample()
        baseline=deepcopy(pred)
        for field,changed in [('age','Дети'),('population','Другая группа'),('text','Не рекомендуется.'),
                              ('outcome','Другой исход'),('action','Другое действие'),
                              ('thresholds','< 17'),('conditions','Только при условии'),
                              ('direction','negative'),('timing','12 недель'),('dosage','9999 мг'),
                              ('limitations','Дополнительное исключение'),('kind','result')]:
            with self.subTest(field=field):
                pred=deepcopy(baseline)
                pred['evidence_cards'][0][field]=changed
                report=compare_projects(gold,pred)
                self.assertEqual((report['tp'],report['fp'],report['fn']),(18,1,1))
                self.assertIn(field,report['unmatched_predictions'][0]['differences'])
                self.assertLess(score(identifiers(gold),identifiers(pred))['f1'],1)
                self.assertIsNone(report['meaning']['rate'])
        self.assertEqual(gold['evidence_cards'][0]['age'],'Взрослые')

    def test_float_format_legacy_records_and_triplet(self):
        g,p=sample()
        g['evidence_cards'][0]['thresholds']='≥ 2,5 мг'
        p['evidence_cards'][0]['thresholds']='>= 2.5 мг'
        migrate(p)
        self.assertEqual(compare_projects(g,p)['f1'],1)
        p['evidence_cards'][0]['knowledge']['predicate']='не рекомендуется для'
        self.assertIn('predicate',compare_projects(g,p)['unmatched_predictions'][0]['differences'])

    def test_routing_is_distinct_and_categories_do_not_rematch(self):
        g,p=sample()
        r=p['recommendations'][0]
        r['section']='4'
        for c in p['evidence_cards']:
            if c['id'] in r['evidence_ids']:
                c['section']='4'
        report=compare_projects(g,p)
        self.assertEqual(report['tp'],19)
        self.assertEqual(report['by_section']['2']['fn'],len(r['evidence_ids']))
        self.assertIsNone(report['by_section']['4']['f1'])
        self.assertEqual(report['by_section']['4']['fp'],len(r['evidence_ids']))
        self.assertEqual(report['by_direction']['negative']['gold'],2)
        self.assertEqual(report['by_direction']['conditional']['gold'],4)
        self.assertEqual(report['coverage']['processed'],43)
        self.assertEqual(report['resources']['requests'],0)

    def test_duplicate_costs_one_false_positive(self):
        g,p=sample()
        c=deepcopy(p['evidence_cards'][0])
        c['id']='extra'
        p['evidence_cards'].append(c)
        p['recommendations'][0]['evidence_ids'].append('extra')
        result=compare_projects(g,p)
        self.assertEqual((result['tp'],result['fp'],result['fn']),(19,1,0))
        self.assertEqual(result['unmatched_predictions'][0]['differences'],['duplicate'])
        self.assertEqual(result['exact_duplicates']['count'],1)
        self.assertEqual(result['recall'],1)

    def test_skip_rejected_and_handle_empty_predictions(self):
        g,p=sample()
        for x in p['recommendations']+p['evidence_cards']:
            x['status']='rejected'
        v=compare_projects(g,p)
        self.assertEqual((v['predicted'],v['fn'],v['recall'],v['f1']),(0,19,0,0))
        self.assertIsNone(v['precision'])
        self.assertIsNone(v['citations']['rate'])
        with self.assertRaisesRegex(ValueError,'нет подтверждённых'):
            compare_projects(p,g)

    def test_manual_alignment_is_explicit_and_snapshot_bound(self):
        g,p=sample()
        c=p['evidence_cards'][2]
        c['text']='Рекомендуется подробный сбор анамнеза для поиска возможной причины ЖДА.'
        cid=c['id']
        self.assertEqual(compare_projects(g,p)['fp'],1)
        review=review_template(g,p)
        review['pairs']=[dict(gold_id=cid,prediction_id=cid,reason='Тест ручной сверки.')]
        with self.assertRaisesRegex(ValueError,'подтверждены'):
            compare_projects(g,p,review=review)
        review['support'][cid]=True
        result=compare_projects(g,p,review=review)
        self.assertEqual(result['tp'],19)
        self.assertEqual(result['meaning'],dict(checked=1,supported=1,rate=1))
        review['pairs']*=2
        with self.assertRaisesRegex(ValueError,'повторное'):
            compare_projects(g,p,review=review)
        review['pairs'].pop()
        c['age']='Дети'
        with self.assertRaisesRegex(ValueError,'новый шаблон'):
            compare_projects(g,p,review=review)
        review['predictions_sha256']=review_template(g,p)['predictions_sha256']
        with self.assertRaisesRegex(ValueError,'защищённые'):
            compare_projects(g,p,review=review)

    def test_negative_manual_support_disallows_automatic_pair(self):
        g,p=sample()
        review=review_template(g,p)
        review['support'][p['evidence_cards'][0]['id']]=False
        result=compare_projects(g,p,review=review)
        self.assertEqual(result['tp'],18)
        self.assertEqual(result['meaning']['rate'],0)
        self.assertEqual(result['unmatched_predictions'][0]['differences'],['unsupported'])

    def test_gold_integrity_and_document_identity(self):
        g,p=sample()
        with self.assertRaisesRegex(ValueError,'на проверке'):
            compare_projects(p,p)
        g['documents'][0]['sha256']='a'*64
        with self.assertRaisesRegex(ValueError,'одинаковые PDF'):
            compare_projects(g,p)

    def test_real_pdf_recheck_catches_false_export_flag(self):
        g,p=sample()
        result=compare_projects(g,p,pdf_dir=ROOT/'corpus')
        self.assertEqual(result['citations']['found'],19)
        c=p['evidence_cards'][0]
        c['quote']='There is no such quotation in this source.'
        self.assertTrue(c['quote_found'])
        v=compare_projects(g,p,pdf_dir=ROOT/'corpus')
        self.assertEqual(v['citations']['missing_ids'],[c['id']])
        self.assertEqual(v['citations']['method'],'pdf')
        with self.assertRaisesRegex(ValueError,'цитаты'):
            compare_projects(
                dict(g,evidence_cards=[dict(g['evidence_cards'][0],quote=c['quote'])]+g['evidence_cards'][1:]),
                p,pdf_dir=ROOT/'corpus')

    def test_api_is_read_only_and_compares_the_automatic_snapshot(self):
        with tempfile.TemporaryDirectory() as td, patch.object(app,'DATA',Path(td)),patch.object(app,'current_job',None):
            g,p=sample()
            app.demo()
            d,auto=app.load()
            d['evidence_cards'][0]['text']='Правка пользователя без изменения снимка.'
            app.persist(d,auto)
            before={f.name:digest(f.read_bytes()) for f in Path(td).iterdir()}
            def upload(obj,project_id=d['project']['id']):
                data=json.dumps(obj,ensure_ascii=False).encode('utf-8')
                return app.api_evaluate(UploadFile(file=BytesIO(data),filename='test.json'),project_id)
            v=upload(g)
            self.assertEqual(v['f1'],1)
            self.assertEqual(v['citations']['method'],'pdf')
            with self.assertRaisesRegex(ValueError,'на проверке'):upload(p)
            with self.assertRaisesRegex(ValueError,'другой проект'):upload(g,'old')
            with self.assertRaisesRegex(ValueError,'формат'):upload({})
            self.assertEqual(before,{f.name:digest(f.read_bytes()) for f in Path(td).iterdir()})
