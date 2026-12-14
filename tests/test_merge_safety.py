"""Editorial fixes must survive merges, repeated extraction, and rejection."""
from copy import deepcopy
from io import BytesIO
import unittest

from docx import Document

from evaluate import fixture
from exporter import render_docx, render_txt
from extract import card, extract
from logic import (add_card, biblio, criterion, edit, linked, make_project, merge,
                   process)
from models import validate


def sample(*rows):
    d=make_project()
    doc=biblio(b'example','example.pdf')
    doc.update(pages=len(rows),processed_pages=list(range(1,len(rows)+1)),status='ok')
    d['documents'].append(doc)
    for i,row in enumerate(rows,1):
        add_card(d,doc,i,row,row['quote'],manual=True)
    return validate(d)


def claim(text):
    return card(text,text,'Проверка записи','Сверка',section='2')


def ids(d):
    return [r['id'] for r in d['recommendations']]


class MergeSafety(unittest.TestCase):
    def test_distinct_tests_with_empty_slots_cannot_be_merged(self):
        d=sample(*(next(extract('Рекомендуется измерить уровень '+name+'.'))
                   for name in ('ферритина','гемоглобина')))
        before=deepcopy(d)
        with self.assertRaisesRegex(ValueError,'действие и цель'):
            merge(d,ids(d))
        self.assertEqual(before,d)

    def test_measurement_and_threshold_changes_with_equal_bare_numbers(self):
        for a,b in [('5 мг','5 мкг'),('5 г/дл','5 г/л'),('< 5','> 5'),
                    ('−5','5'),('10 дней и 5 баллов','5 дней и 10 баллов')]:
            with self.subTest(a=a,b=b):
                d=sample(claim('Значение '+a),claim('Значение '+b))
                with self.assertRaisesRegex(ValueError,'единицы'):
                    merge(d,ids(d))

    def test_preserve_paraphrase_sources_and_recheck_edited_group(self):
        d=sample(claim('Проверить запись.'),claim('Выполнить проверку записи.'))
        merge(d,ids(d))
        r=d['recommendations'][0]
        self.assertEqual([c['page'] for c in linked(d,r)],[1,2])
        edit(d,dict(id=r['id'],cards=[dict(id=r['evidence_ids'][1],action='Другое действие')]))
        self.assertTrue(r['issues'])
        with self.assertRaisesRegex(ValueError,'Нельзя подтвердить'):
            edit(deepcopy(d),dict(id=r['id'],status='approved'))

    def test_merge_cannot_silently_replace_edited_wording(self):
        d=sample(claim('Проверить запись.'),claim('Проверить запись.'))
        first,second=ids(d)
        edit(d,dict(id=second,statement='Сохранённая правка.'))
        with self.assertRaisesRegex(ValueError,'правка'):
            merge(d,[first,second])
        edit(d,dict(id=first,statement='Сохранённая правка.'))
        merge(d,[first,second])
        self.assertEqual(validate(d)['recommendations'][0]['statement'],'Сохранённая правка.')

    def test_retry_after_edit_does_not_revive_an_old_version(self):
        data=fixture(['We recommend taking a detailed history to identify the cause of IDA.'])
        d=make_project()
        process(d,data,'sample.pdf')
        c=d['evidence_cards'][0]
        edit(d,dict(id=ids(d)[0],cards=[dict(id=c['id'],text='Ручная правка.')]))
        before=deepcopy(d)
        process(d,data,'sample.pdf')
        for field in ('evidence_cards','recommendations','expert_edits'):
            self.assertEqual(validate(d)[field],before[field])

    def test_reject_preserves_criterion_but_excludes_it_from_draft(self):
        text='Выполнена проверка записи.'
        for fields in ({},{'criterion':text,'criterion_status':'pending'}):
            with self.subTest(fields=fields):
                d=sample(claim('Проверить запись.'))
                r=d['recommendations'][0]
                edit(d,dict(id=r['id'],status='approved',criterion=text,criterion_status='approved'))
                edit(d,dict(id=r['id'],status='rejected',**fields))
                q=criterion(validate(d),r)
                self.assertEqual((q['text'],q['status']),(text,'rejected'))
                self.assertNotIn(text,render_txt(d))
                self.assertNotIn(text,' '.join(p.text for p in Document(BytesIO(render_docx(d))).paragraphs))
                edit(d,dict(id=r['id'],status='pending'))
                self.assertEqual(criterion(validate(d),r)['text'],text)
                self.assertNotEqual(criterion(d,r)['status'],'approved')
                edit(d,dict(id=r['id'],criterion=None))
                self.assertIsNone(criterion(validate(d),r))
