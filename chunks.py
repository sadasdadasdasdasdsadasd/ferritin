from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
import re

from extract import norm


@dataclass(frozen=True, slots=True)
class Chunk:
    text: str
    pages: tuple[int, ...]
    _starts: tuple[int, ...] = field(repr=False)

    def locate(self, quote: str) -> list[dict]:
        needle = norm(quote)
        if not needle:
            return []
        start = self.text.find(needle)
        if start < 0:
            return []
        stop = start + len(needle)
        parts = []
        for i in range(bisect_right(self._starts, start) - 1, len(self.pages)):
            if self._starts[i] >= stop:
                break
            end = self._starts[i + 1] - 1 if i + 1 < len(self.pages) else len(self.text)
            part = self.text[max(start, self._starts[i]):min(stop, end)]
            if part:
                parts.append({"page": self.pages[i], "quote": part})
        return parts


_PUNCT = re.compile(r"""(?<![.!?…])[.!?…]+[»”"')\]]*(?= )""")
_ABBREVIATIONS = {
    "e.g.", "i.e.", "dr.", "fig.", "vs.", "etc.", "табл.", "рис.", "см.",
    "стр.", "напр.", "гл.", "т.е.", "т.к.", "проф.",
}


def _sentence_ends(text):
    ends = []
    for match in _PUNCT.finditer(text):
        end = match.end()
        if match[0] == ".":
            token = text[max(0, end - 12):end].rsplit(" ", 1)[-1]
            if token.casefold() in _ABBREVIATIONS:
                continue
        ends.append(end)
    ends.append(len(text))
    return ends


def _windows(text, limit, overlap):
    ends = _sentence_ends(text)
    start = covered = 0
    while start + limit < len(text):
        cap = start + limit
        k = bisect_right(ends, cap)
        if k and ends[k - 1] > covered:
            stop = ends[k - 1]
        else:
            space = text.rfind(" ", covered + 1, cap + 1)
            stop = space if space > covered else cap
        yield start, stop

        following = stop + (text[stop] == " ")
        target = max(start + 1, stop - overlap)
        if k and stop == ends[k - 1] and ends[k] - following <= limit:
            target = max(target, ends[k] - limit)
        elif following > stop:
            word_end = text.find(" ", following, following + limit + 1)
            if word_end < 0:
                word_end = min(len(text), following + limit)
            target = max(target, word_end - limit)
        if not overlap or target >= stop:
            start = following
        else:
            j = bisect_left(ends, target - 1)
            if ends[j] + 1 < stop:
                start = ends[j] + 1
            else:
                space = text.find(" ", target - 1, stop - 1)
                start = space + 1 if space >= 0 else target
            if text[start] == " ":
                start += 1
        covered = stop
    yield start, len(text)


def _chunks(run, limit, overlap):
    if not run:
        return
    starts = []
    offset = 0
    for _, page in run:
        starts.append(offset)
        offset += len(page) + 1
    text = " ".join(page for _, page in run)
    for start, stop in _windows(text, limit, overlap):
        first = bisect_right(starts, start) - 1
        last = bisect_left(starts, stop)
        yield Chunk(
            text[start:stop],
            tuple(run[i][0] for i in range(first, last)),
            (0,) + tuple(pos - start for pos in starts[first + 1:last]),
        )


def make_chunks(pages: dict[int, str], max_chars: int = 2400,
                overlap: int = 300) -> list[Chunk]:
    if type(max_chars) is not int or type(overlap) is not int or not 0 <= overlap < max_chars:
        raise ValueError("Необходимо 0 ≤ overlap < max_chars, оба параметра целые")
    if any(type(p) is not int or p < 1 for p in pages):
        raise ValueError("Нумерация страниц PDF начинается с 1")
    result = []
    run = []
    for number, raw in sorted(pages.items()):
        page = norm(raw)
        if not page:
            continue
        if run and number != run[-1][0] + 1:
            result.extend(_chunks(run, max_chars, overlap))
            run = []
        run.append((number, page))
    result.extend(_chunks(run, max_chars, overlap))
    return result
