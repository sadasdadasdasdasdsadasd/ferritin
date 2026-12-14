"""Проверки от загрузки PDF до сохранения правок и выгрузки. Сеть не нужна."""
import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

import jsonschema
import pymupdf
from docx import Document
from fastapi import UploadFile

import app as a
from extract import quote_on
from logic import DEFAULT, get, linked, update_conflicts
from models import ROOT, validate


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old = a.DATA
        self.addCleanup(setattr, a, 'DATA', old)
        a.DATA = Path(self.tmp.name)

    def send(self, filename, data):
        return a.upload([UploadFile(file=BytesIO(data), filename=filename)])

    def test_upload_edit_open_retry_and_word(self):
        a.change('project', DEFAULT.copy())
        s = self.send('test.pdf', (a.CORPUS/'BSG_2021.pdf').read_bytes())
        pid = s['project']['id']
        self.assertEqual(len(s['evidence_cards']), 16)
        r = next(r for r in s['recommendations'] if 'анамнез' in r['statement'])
        self.assertEqual([c['page'] for c in linked(s,r)], [1,5])
        text = 'Учебная редакция. '+r['statement']
        a.change('edit', dict(id=r['id'], statement=text, status='pending', cards=[]))
        a.change('project', DEFAULT.copy())
        a.change('open', dict(id=pid))
        a.change('reprocess', dict(id=s['documents'][0]['id']))
        d,auto = a.load()
        self.assertEqual(len(d['evidence_cards']),16)
        self.assertEqual(get(d['recommendations'],r['id'])['statement'],text)
        self.assertEqual(get(auto['recommendations'],r['id'])['statement'],r['statement'])
        self.assertEqual(len(d['expert_edits']),1)
        self.assertIn(text, a.api_export('txt').body.decode())
        doc = Document(BytesIO(a.api_export('docx').body))
        self.assertIn(text,'\n'.join(p.text for p in doc.paragraphs))
        for ext, obj in [('json',d),('auto',auto)]:
            self.assertEqual(json.loads(a.api_export(ext).body),obj)
            jsonschema.Draft202012Validator(a.read(ROOT/'schema.json')).validate(validate(obj))

    def test_all_locations_and_example_schema(self):
        d,auto=a.load()
        self.assertEqual([len(d[k]) for k in ('documents','evidence_cards','recommendations')],[3,19,11])
        self.assertEqual(d['processing_report']['processed_pages'],43)
        self.assertEqual(len(auto['expert_edits']),0)
        for c in d['evidence_cards']:
            raw=a.page_data(d,c['document_id'],c['page'])
            self.assertTrue(quote_on(c['quote'],raw))
        self.assertTrue(a.page_data(d,d['documents'][0]['id'],1,True).startswith(b'\x89PNG'))

    def test_reject_changed_numbers_or_dropped_exception(self):
        d,_=a.load()
        r=next(r for r in d['recommendations'] if 'колоноскоп' in r['statement'])
        for text in ['Авторы рекомендуют отложить терапию.',r['statement']+' Через 987 дней.']:
            with self.assertRaisesRegex(ValueError,'Нельзя подтвердить'):
                a.change('edit',dict(id=r['id'],statement=text,status='approved'))
        self.assertEqual(d,a.load()[0])

    def test_partial_and_corrupt_input_do_not_erase_results(self):
        d,_=a.load()
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((70,70),'This page has readable text but no eligible claims.')
            pdf.new_page()
            partial=self.send('partial.pdf',pdf.tobytes())
        doc=partial['documents'][-1]
        self.assertEqual((doc['status'],doc['skipped_pages']),('partial',[2]))
        failed=self.send('broken.pdf', b'not a PDF')
        self.assertEqual(failed['documents'][-1]['status'],'error')
        self.assertEqual(failed['recommendations'],d['recommendations'])
        self.assertTrue(failed['processing_report']['errors'])

    def test_manual_and_invalid_quote(self):
        d,_=a.load()
        with self.assertRaisesRegex(ValueError,'Цитата не найдена'):
            a.change('from_quote',dict(document_id=d['documents'][0]['id'],page=1,quote='Вымышленная цитата для теста'))
        s=a.change('manual',dict(statement='Уточнить применимость.',section='7'))
        r=s['recommendations'][-1]
        self.assertEqual((r['origin'],r['evidence_ids']),('expert',[]))
        self.assertEqual(len(a.load()[1]['recommendations']),11)

    def test_synthetic_conflict_retains_both_cards(self):
        d,_=a.load()
        pair=linked(d,d['recommendations'][0])
        self.assertEqual(len(pair),2)
        pair[0]['direction'],pair[1]['direction']='positive','negative'
        update_conflicts(d)
        self.assertIn([c['id'] for c in pair],[p['evidence_ids'] for p in d['conflicts']])
        self.assertEqual(len(d['evidence_cards']),19)

if __name__ == '__main__':
    unittest.main()
