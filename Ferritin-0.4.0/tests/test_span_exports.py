"""Check attribution in both exported formats without writing files."""
import unittest
from io import BytesIO

from docx import Document

from exporter import render_docx, render_txt


class SpanExports(unittest.TestCase):
    def setUp(self):
        self.card = dict(id="ev_1", document_id="paper", page=1, quote="One page.",
                         quote_found=True, kind="result", rule="Правила", status="approved")
        self.project = {
            "project": {"title": "Проверка выгрузки"},
            "documents": [{"id": "paper", "filename": "trial.pdf"}],
            "evidence_cards": [self.card],
            "recommendations": [dict(id="r1", section="3", statement="Тестовый результат.",
                                     status="approved", evidence_ids=["ev_1"])],
        }

    def exports(self):
        txt = render_txt(self.project)
        word = Document(BytesIO(render_docx(self.project)))
        return txt, "\n".join(p.text for p in word.paragraphs)

    def test_legacy_and_empty_spans_match(self):
        legacy = self.exports()
        self.card["source_spans"] = []
        self.assertEqual(legacy, self.exports())
        for text in legacy:
            self.assertIn("[1] trial.pdf   ·   PDF, с. 1", text)
            self.assertIn("Карточка ev_1\n«One page.»", text)
            self.assertNotIn("Ollama", text)

    def test_method_is_attached_to_single_page_ollama_quote(self):
        self.card["rule"] = "Ollama · qwen2.5:7b"
        for text in self.exports():
            self.assertIn("Метод извлечения — Ollama · qwen2.5:7b\n«One page.»", text)

    def test_each_fragment_has_its_own_page_and_model(self):
        spans = [{"page": 1, "quote": "First group < 5%"},
                 {"page": 2, "quote": "& second group ≥ 6%"},
                 {"page": 3, "quote": "at follow-up."}]
        self.card.update(source_spans=spans, quote=" ".join(s["quote"] for s in spans),
                         rule="Ollama · qwen2.5:3b")
        for text in self.exports():
            self.assertNotIn(self.card["quote"], text)
            self.assertEqual(text.count("Карточка ev_1"), len(spans))
            self.assertIn("Одобрено редактором", text)
            lines = text.splitlines()
            for n, span in enumerate(spans, 1):
                fragment = "«" + span["quote"] + "»"
                self.assertEqual(lines.count(fragment), 1)
                label = lines[lines.index(fragment) - 1]
                self.assertIn(f"[1] trial.pdf   ·   PDF, с. {span['page']}", label)
                self.assertIn(f"Фрагмент {n} из 3", label)
                self.assertIn("Ollama · qwen2.5:3b", label)

    def test_unconfirmed_spans_never_appear_as_approved(self):
        self.card.update(quote="One page.", quote_found=False, source_spans=[
            {"page": 1, "quote": "One"}, {"page": 2, "quote": "page."}])
        for text in self.exports():
            self.assertNotIn("Одобрено редактором", text)
            self.assertIn("Не удалось подтвердить все фрагменты", text)
            self.assertNotIn("Метод извлечения", text)


if __name__ == "__main__":
    unittest.main()
