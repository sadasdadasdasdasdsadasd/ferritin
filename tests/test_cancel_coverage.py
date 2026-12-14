"""Model cancellation takes effect between requests, not between local inserts."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from extract import card
import llm_jobs
from logic import make_project, process
from models import ROOT, validate


class CancelCoverage(unittest.TestCase):
    def setUp(self):
        self.src = ROOT/'examples'/'implicit_ru.pdf'
        self.d = make_project()
        doc = process(self.d, self.src.read_bytes(), self.src.name)
        self.auto = deepcopy(self.d)
        self.job = llm_jobs.new_run(self.d, doc, 1, 2, 'fixture', 'digest')
        pages, _ = llm_jobs._prepare(self.d, self.src, self.job)
        quote = ' '.join(pages.values())
        first = card(quote, quote, 'Анализ', 'Проверка', section='2')
        first.pop('rule')
        self.batch = {'cards': [first, dict(first, outcome='Второй исход')]}
        self.route = dict(section='2', reason='Диагностика')
        self.review = dict(verdict='supported', reason='Подтверждено')

    def simulate(self, responses, cancel_after=None, separate=False, judge=False):
        self.job.update(strategy='separate' if separate else 'joint',
                        judge='fixture' if judge else None)
        stop = threading.Event()
        def send(_):
            i = request.call_count
            if i == cancel_after:
                stop.set()
            value = responses[i-1]
            if isinstance(value, Exception):
                raise value
            return dict(done=True, done_reason='stop', prompt_eval_count=10, eval_count=4,
                        message=dict(role='assistant', content=json.dumps(value)))
        with tempfile.TemporaryDirectory() as tmp, patch('local_llm._post', side_effect=send) as request:
            llm_jobs.run(self.d, self.auto, self.src, self.job, Path(tmp), lambda *_: None, stop.is_set)
            lines = (Path(tmp)/(self.job['id']+'.jsonl')).read_text(encoding='utf-8').splitlines()
            self.audit = json.loads(lines[1])
            self.assertEqual(json.loads(lines[-1])['job'], self.job)
            self.assertEqual(request.call_count, len(responses))
        self.assertEqual(self.job['usage'][0]['requests'], len(responses))
        self.assertEqual(self.job['requests'], len(responses))
        self.assertEqual(self.d['processing_report']['requests'], len(responses))
        self.assertEqual(self.audit['card_ids'], self.job['card_ids'])
        self.assertEqual(validate(self.d), validate(self.auto))
        if cancel_after:
            self.assertEqual(self.job['status'], 'cancelled')
            self.assertEqual(self.job['input_tokens'], 10 * len(responses))
            self.assertEqual(self.job['output_tokens'], 4 * len(responses))

    def check_interrupted(self, saved):
        self.assertEqual(self.job['added'], saved)
        self.assertEqual(self.job['rejected'], 0)
        self.assertEqual(self.job['done'], 0)
        self.assertEqual(self.job['failed_chunks'], [1])
        self.assertEqual(self.job['skipped_pages'], [1, 2])
        self.assertIn('Остановлено', self.audit['error'])

    def test_cancel_while_extracting_finishes_local_inserts(self):
        self.simulate([self.batch], cancel_after=1)
        self.assertEqual(len(self.d['evidence_cards']), 2)
        self.assertEqual(self.job['done'], 1)
        self.assertEqual(self.job['skipped_pages'], [])
        self.assertEqual(self.job['failed_chunks'], [])

    def test_cancel_before_router(self):
        self.simulate([self.batch], cancel_after=1, separate=True)
        self.check_interrupted(0)

    def test_cancel_during_router_does_not_call_judge(self):
        self.simulate([self.batch, self.route], cancel_after=2, separate=True, judge=True)
        self.check_interrupted(0)

    def test_cancel_during_judge_keeps_completed_row_only(self):
        self.simulate([self.batch, self.review], cancel_after=2, judge=True)
        self.check_interrupted(1)
        self.assertEqual(self.d['evidence_cards'][0]['review']['verdict'], 'supported')

    def test_cancel_during_final_check_keeps_whole_window(self):
        self.simulate([self.batch, self.review, self.review], cancel_after=3, judge=True)
        self.assertEqual(self.job['added'], 2)
        self.assertEqual(self.job['done'], 1)
        self.assertEqual(self.job['skipped_pages'], [])

    def test_router_failure_leaves_pages_incomplete(self):
        self.simulate([self.batch, ValueError('Ошибка'), self.route], separate=True)
        self.assertEqual(self.job['status'], 'partial')
        self.assertEqual(self.job['skipped_pages'], [1, 2])
        self.assertEqual(self.job['added'], 1)

    def test_judge_failure_retains_card_with_warning(self):
        self.simulate([self.batch, ValueError('Ошибка'), self.review], judge=True)
        self.assertEqual(self.job['status'], 'partial')
        self.assertEqual(self.job['skipped_pages'], [1, 2])
        self.assertEqual(self.job['added'], 2)
        self.assertEqual(self.d['evidence_cards'][0]['review']['verdict'], 'error')
