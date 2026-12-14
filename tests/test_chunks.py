"""Window boundaries and exact reconstruction of normalized source quotes."""
import unittest

from chunks import make_chunks
from extract import norm


class ChunksTest(unittest.TestCase):
    def test_normalization_and_first_occurrence(self):
        pages = {2: "Данные и цифры.", 1: "  Дан-\nные  и\tцифры.  ７,5\u00a0г/л.  "}
        chunk, = make_chunks(pages)
        self.assertEqual(chunk.text, "Данные и цифры. 7,5 г/л. Данные и цифры.")
        self.assertEqual(chunk.pages, (1, 2))
        self.assertEqual(chunk.locate("Дан-\nные   и цифры."),
                         [{"page": 1, "quote": "Данные и цифры."}])
        self.assertEqual(chunk.locate(" 7,5\nг/л.  "), [{"page": 1, "quote": "7,5 г/л."}])
        for absent in ("", "  \n", "\u00ad", "7.5 г/л", "данные", "8 г/л"):
            self.assertEqual(chunk.locate(absent), [])

    def test_page_break_inside_a_sentence(self):
        pages = {6: "Предисловие завершено. Начало фразы",
                 7: "продолжено здесь. Ещё одно предложение."}
        quote = "Начало фразы продолжено здесь."
        chunks = make_chunks(pages, max_chars=len(quote), overlap=10)
        found = next(c for c in chunks if quote in c.text)
        self.assertEqual(found.pages, (6, 7))
        self.assertEqual(found.locate(quote), [
            {"page": 6, "quote": "Начало фразы"},
            {"page": 7, "quote": "продолжено здесь."},
        ])
        self.assertTrue(all(len(c.text) <= len(quote) for c in chunks))
        self.assertEqual(chunks[0].locate("продолжено здесь"), [])

    def test_do_not_remove_page_final_hyphen(self):
        chunk, = make_chunks({3: "12 г/л.", 2: "ние не более", 1: "Значе-\n"})
        self.assertEqual(chunk.text, "Значе- ние не более 12 г/л.")
        self.assertEqual(chunk.locate("Значение"), [])
        self.assertEqual(chunk.locate("Значе- ние не более 12"), [
            {"page": 1, "quote": "Значе-"},
            {"page": 2, "quote": "ние не более"},
            {"page": 3, "quote": "12"},
        ])
        self.assertEqual(chunk.locate("ние не более"), [{"page": 2, "quote": "ние не более"}])

    def test_missing_pages_break_context(self):
        self.assertEqual(make_chunks({}), [])
        self.assertEqual(make_chunks({1: "\u00ad", 2: "\n\t "}), [])
        chunks = make_chunks({2: "а", 3: " \n ", 4: "б", 7: "в", 8: "г"})
        self.assertEqual([(c.text, c.pages) for c in chunks],
                         [("а", (2,)), ("б", (4,)), ("в г", (7, 8))])
        self.assertFalse(any(c.locate("а б") or c.locate("б в") for c in chunks))

    def test_complete_sentences_and_overlap(self):
        chunks = make_chunks({1: "One. Two. Three. Four."}, 15, 6)
        self.assertEqual([c.text for c in chunks], ["One. Two.", "Two. Three.", "Three. Four."])
        chunks = make_chunks({1: "First. Fig. 2 shows 8.5. Last."}, 17, 0)
        self.assertIn("Fig. 2 shows 8.5.", [c.text for c in chunks])

    def test_unbroken_token(self):
        chunks = make_chunks({1: "ABCDEFGHIJKLMN"}, 5, 2)
        self.assertEqual([c.text for c in chunks], ["ABCDE", "DEFGH", "GHIJK", "JKLMN"])
        self.assertEqual("".join(c.text for c in make_chunks({1: "X"*8801}, 2000, 0)), "X"*8801)

    def test_long_sentence_across_many_page_and_word_boundaries(self):
        # Unique letters let us check coverage independently of window indices.
        letters = [chr(0x4e00 + i) for i in range(210)]
        pages = {p+1: " ".join("".join(letters[j:min(j+9, 30*(p+1))])
                               for j in range(30*p, 30*(p+1), 9)) for p in range(7)}
        source = " ".join(pages.values())
        for limit in (1, 2, 7, 11, 29, 42, 112):
            for overlap in {0, limit//3, limit-1}:
                with self.subTest(limit=limit, overlap=overlap):
                    seen = set()
                    for chunk in make_chunks(pages, limit, overlap):
                        self.assertTrue(chunk.text)
                        self.assertIn(chunk.text, source)
                        self.assertEqual(chunk.text, norm(chunk.text))
                        self.assertLessEqual(len(chunk.text), limit)
                        parts = chunk.locate(chunk.text)
                        self.assertEqual(tuple(x["page"] for x in parts), chunk.pages)
                        self.assertEqual(" ".join(x["quote"] for x in parts), chunk.text)
                        for x in parts:
                            self.assertIn(x["quote"], pages[x["page"]])
                        seen.update(chunk.text)
                    self.assertTrue(seen.issuperset(letters))

    def test_invalid_parameters(self):
        for limit, overlap in ((0, 0), (2, 2), (2, 3), (3, -1), (4.5, 1)):
            with self.assertRaises(ValueError):
                make_chunks({1: "abc"}, limit, overlap)
        with self.assertRaises(ValueError):
            make_chunks({0: "not a PDF page"})


if __name__ == "__main__":
    unittest.main()
