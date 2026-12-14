"""No external process, model, network connection or clinical reference is needed."""
import json
import unittest
from unittest.mock import patch

from extract import card
from local_llm import PAGE_BYTES, RESPONSE_BYTES, TIMEOUT, extract_local

MODEL = "qwen2.5:7b"
PAGE = "In adults with iron deficiency anemia, the mean hemoglobin increased by 8 g/L."
ROW = dict(
    quote=PAGE,
    text="У взрослых с железодефицитной анемией средняя концентрация гемоглобина выросла на 8 г/л.",
    kind="result", direction="descriptive", section="3",
    population="Пациенты с ЖДА", age="Взрослые", action=None, outcome="Прирост гемоглобина",
    conditions=None, dosage=None, timing=None, thresholds=None, limitations=None,
)


def response(*rows, **changes):
    return json.dumps({
        "done": True, "done_reason": "stop", "prompt_eval_count": 200, "eval_count": 100,
        "message": {"role": "assistant", "content": json.dumps({"cards": list(rows)})},
        **changes
    }).encode()


class OllamaTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("local_llm.http.client.HTTPConnection")
        self.socket = patcher.start()
        self.addCleanup(patcher.stop)
        self.connection = self.socket.return_value
        self.response = self.connection.getresponse.return_value
        self.response.status = 200
        self.response.read.return_value = response(ROW)
        self.stats = {}

    def test_local_endpoint_and_card_shape(self):
        answer = extract_local(PAGE.replace("hemoglobin", "hemo-\nglobin"), MODEL, self.stats)
        self.socket.assert_called_once_with("127.0.0.1", 11434, timeout=TIMEOUT)
        method, route, body, headers = self.connection.request.call_args.args
        self.assertEqual((method, route), ("POST", "/api/chat"))
        self.assertEqual(headers["Content-Type"], "application/json")
        request = json.loads(body)
        self.assertEqual(request["model"], MODEL)
        self.assertFalse(request["stream"])
        self.assertIn("cards", request["format"]["properties"])
        self.assertEqual(request["messages"][1]["role"], "user")
        self.assertEqual(json.loads(request["messages"][1]["content"]), {"page": PAGE})
        self.assertEqual(len(answer), 1)
        self.assertEqual(set(answer[0]), set(card("x", "x", None, None, section="3")))
        self.assertEqual(answer[0], {**ROW, "rule": "Ollama · " + MODEL})
        self.assertIsNone(answer[0]["dosage"])
        self.assertEqual(self.stats, dict(requests=1, input_tokens=200, output_tokens=100))
        self.connection.close.assert_called_once()

    def test_russian_and_empty_results(self):
        russian = "При ЖДА авторы рекомендуют уточнить анамнез."
        row = dict(ROW, quote=russian, text=russian, kind="recommendation",
                   direction="positive", section="2", population=None, age=None,
                   action="Сбор анамнеза", outcome=None)
        self.response.read.return_value = response(row)
        self.assertEqual(extract_local(russian, MODEL, self.stats)[0]["text"], russian)
        self.response.read.return_value = response()
        self.assertEqual(extract_local(PAGE, MODEL, self.stats), [])
        self.assertEqual(self.stats, dict(requests=2, input_tokens=400, output_tokens=200))

    def test_reject_invalid_model_and_unsupported_pages_before_network(self):
        for raw, name in [(" ", MODEL), ("я" * PAGE_BYTES, MODEL), (PAGE, ""),
                          (PAGE, "https://example.invalid/m"), (PAGE, "gpt-oss:120b-cloud")]:
            with self.subTest(name=name, size=len(raw)), self.assertRaises(ValueError):
                extract_local(raw, name, self.stats)
        self.socket.assert_not_called()
        self.assertEqual(self.stats["requests"], 0)

    def test_malformed_card_fails_entire_page(self):
        for invalid in [dict(ROW, section=2), dict(ROW, status="approved"),
                        dict(ROW, text="English only"), dict(ROW, direction="negative"),
                        dict(ROW, quote=PAGE.replace("8", "25")), {"quote": PAGE}]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.response.read.return_value = response(ROW, invalid)
                extract_local(PAGE, MODEL, self.stats)
        self.assertEqual(self.stats, dict(requests=6, input_tokens=1200, output_tokens=600))

    def test_api_failure_is_never_an_empty_result(self):
        for raw in [b"not JSON", b"[]", b'{"error": "server error"}',
                    response(done=False), response(done_reason="length"),
                    response(message={"role": "assistant", "content": "{bad"}),
                    response(message={}), response(eval_count=None),
                    response(prompt_eval_count=-1), response(prompt_eval_count=True),
                    b" " * (RESPONSE_BYTES + 1)]:
            with self.subTest(sample=raw[:50]), self.assertRaises(ValueError):
                self.response.read.return_value = raw
                extract_local(PAGE, MODEL, self.stats)
        self.assertEqual(self.stats["requests"], 11)

    def test_truncation_charged_but_not_accepted(self):
        self.response.read.return_value = response(ROW, done_reason="length")
        with self.assertRaisesRegex(ValueError, "лимит"):
            extract_local(PAGE, MODEL, self.stats)
        self.assertEqual(self.stats, dict(requests=1, input_tokens=200, output_tokens=100))

    def test_timeout_and_http_status(self):
        for code in (302, 404, 500):
            self.response.status = code
            with self.assertRaisesRegex(ValueError, "HTTP " + str(code)):
                extract_local(PAGE, MODEL, self.stats)
        for failure in (TimeoutError, ConnectionRefusedError):
            self.connection.request.side_effect = failure
            with self.assertRaises(ValueError):
                extract_local(PAGE, MODEL, self.stats)
        self.assertEqual(self.stats, dict(requests=5, input_tokens=0, output_tokens=0))
        self.assertEqual(self.connection.close.call_count, 5)


if __name__ == "__main__":
    unittest.main()
