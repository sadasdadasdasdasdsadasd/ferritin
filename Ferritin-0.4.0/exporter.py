"""Editable teaching draft and matching plain text from the same project snapshot."""
from io import BytesIO
import re

SECTIONS = (
    "Краткая информация о заболевании",
    "Диагностика заболевания",
    "Лечение",
    "Медицинская реабилитация и санаторно-курортное лечение",
    "Профилактика и диспансерное наблюдение",
    "Организация оказания медицинской помощи",
    "Дополнительная информация",
)
EMPTY = "Недостаточно материалов"
# XML 1.0 permits tab, newline and CR, but not the other C0 control characters.
_INVALID = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _clean(value):
    return _INVALID.sub("", str(value)).replace("\r\n", "\n").replace("\r", "\n")


def _join(*values, sep="   ·   "):
    return sep.join(str(x) for x in values if x is not None and str(x).strip())


def _reference(doc):
    authors = doc.get("authors") or []
    if isinstance(authors, list):
        authors = ", ".join(authors)
    title = doc.get("title") or doc.get("filename")
    parts = [authors, title, doc.get("journal"), doc.get("year")]
    return " ".join(str(x).strip().rstrip(".") + "." for x in parts if x)


def _edit_labels(history):
    """Summarise saved decisions, never publish superseded claim text."""
    fields = {
        "statement": "формулировка", "comment": "комментарий", "section": "раздел",
        "udd": "УДД", "uur": "УУР", "cards": "карточки", "evidence_ids": "связи с источниками",
        "criterion": "критерий качества", "status": "статус",
    }
    changes = {}
    for entry in history:
        target = entry.get("target_id")
        before, after = entry.get("before") or {}, entry.get("after") or {}
        names = changes.setdefault(target, [])
        for key, name in fields.items():
            if before.get(key) != after.get(key) and name not in names:
                names.append(name)
    return {target: ("Правки редактора — " + ", ".join(names)
                     if names else "Решение редактора зафиксировано")
            for target, names in changes.items()}


def _blocks(data):
    """Yield paragraph roles and text. Numbers refer to this specific export."""
    project = data["project"]
    docs = {d["id"]: d for d in data.get("documents", [])}
    refs = {key: num for num, key in enumerate(docs, 1)}
    cards = {c["id"]: c for c in data.get("evidence_cards", [])
             if c.get("status") != "rejected"}
    edits = _edit_labels(data.get("expert_edits", []))
    criteria = [c for c in data.get("quality_criteria", []) if c.get("status") != "rejected"]
    groups = {str(n): [] for n in range(1, len(SECTIONS) + 1)}
    labels, used = {}, {}
    for rec in data.get("recommendations", []):
        if rec.get("status") == "rejected":
            continue
        section = str(rec.get("section") or "7")
        if section not in groups:
            section = "7"
        groups[section].append(rec)
        labels[rec["id"]] = f"{section}.{len(groups[section])}"
        for cid in rec.get("evidence_ids", []):
            if cid in cards:
                used[cid] = labels[rec["id"]]

    yield "kicker", "Учебный черновик клинических рекомендаций"
    yield "title", project.get("title") or "Тема не указана"
    yield "meta", _join(project.get("age") or "Возраст не указан",
                        "МКБ-10  " + (", ".join(project.get("icd_codes") or []) or "коды не указаны"),
                        project.get("developer_org") or "Разработчик не указан")
    yield "notice", ("Материал для экспертной проверки. Не предназначен для лечения пациентов. "
                     "Отметка редактора отражает решение в учебном проекте.")
    yield "note", ("УДД — уровень достоверности доказательств. УУР — уровень убедительности "
                   "рекомендаций. Приведённые оценки предварительные. Номера страниц "
                   "отсчитываются от первой страницы PDF.")

    for section, items in groups.items():
        yield "heading", f"{section}. {SECTIONS[int(section) - 1]}"
        if not items:
            yield "empty", EMPTY
        for rec in items:
            rid = rec["id"]
            ids = rec.get("evidence_ids") or []
            linked = [cards[i] for i in ids if i in cards]
            expert = rec.get("origin") == "expert"
            ready = (len(linked) == len(ids) and (expert or bool(linked)) and all(
                c.get("quote_found") and c.get("quote") and c.get("page")
                and c.get("document_id") in docs for c in linked))
            approved = rec.get("status") == "approved" and ready
            edited = edits.get(rid)
            if not edited and any(cid in edits for cid in ids):
                edited = "Редактор изменил карточку доказательства"
            if expert:
                origin = "Экспертное дополнение"
            elif rec.get("origin") == "proposal":
                origin = "Предложение по результатам исследования"
            elif linked and all(c.get("kind") == "result" for c in linked):
                origin = "Результат исследования"
            else:
                origin = "По материалам источника"
            yield "approved" if approved else "pending", _join(
                "Тезис " + labels[rid], "Одобрено редактором" if approved else "На проверке",
                origin)
            yield "statement", rec.get("statement") or EMPTY
            if rec.get("comment"):
                yield "comment", "Комментарий. " + rec["comment"]
            yield "grade", _join("УДД " + str(rec.get("udd") or "не определён"),
                                 "УУР " + str(rec.get("uur") or "не определён"),
                                 edited)
            if not ready:
                yield "warning", "Источник не подтверждён. Требуется проверка цитаты и страницы."
            if expert and not linked:
                yield "note", "Авторская формулировка эксперта без ссылки на публикацию."
            issues = list(rec.get("issues") or [])
            for c in linked:
                did = c.get("document_id")
                source = docs.get(did)
                label = (f'[{refs[did]}] {source["filename"]}' if source else "Файл не найден")
                kind = "Результат исследования" if c.get("kind") == "result" else "Рекомендация источника"
                rule = c.get("rule") or ""
                method = "Метод извлечения — " + rule if rule.startswith(("Ollama","API ·")) else None
                # Legacy cards already hold a page-local quote. A joined quote must
                # never be attributed in full to the first page of a multi-page card.
                spans = c.get("source_spans") or [c]
                for n, span in enumerate(spans, 1):
                    part = f"Фрагмент {n} из {len(spans)}" if len(spans) > 1 else None
                    yield "source", _join(label, f'PDF, с. {span.get("page") or "не указана"}',
                                          kind, f'Карточка {c["id"]}', part, method)
                    if span.get("quote"):
                        yield "quote", "«" + span["quote"] + "»"
                if not c.get("quote_found") or not c.get("quote"):
                    yield "warning", ("Не удалось подтвердить все фрагменты цитаты на указанных страницах."
                                      if len(spans) > 1 else "Цитата не найдена на указанной странице.")
                issues.extend(c.get("issues") or [])
            for issue in dict.fromkeys(issues):
                if issue:
                    yield "warning", "Проверить. " + issue

    yield "heading", "Критерии оценки качества медицинской помощи"
    visible = [c for c in criteria if c.get("recommendation_id") in labels]
    if not visible:
        yield "empty", EMPTY
    for n, c in enumerate(visible, 1):
        approved = c.get("status") == "approved"
        yield "approved" if approved else "pending", _join(
            f"Критерий {n}", "Тезис " + labels[c["recommendation_id"]],
            "Одобрено редактором" if approved else "На проверке", "Оценка выполнения — да / нет")
        yield "criterion", c.get("text") or EMPTY

    conflicts = []
    for issue in data.get("conflicts", []):
        targets = list(dict.fromkeys(used[i] for i in issue.get("evidence_ids", []) if i in used))
        if len(targets) >= 2:
            conflicts.append(_join("Тезисы " + ", ".join(targets), issue.get("reason")))
    if conflicts:
        yield "heading", "Возможные противоречия для проверки"
        for message in conflicts:
            yield "warning", message

    yield "heading", "Список литературы"
    if not docs:
        yield "empty", EMPTY
    for did, d in docs.items():
        yield "publication", f"[{refs[did]}] " + _reference(d)
        yield "identifier", _join(d.get("filename"), f'DOI {d["doi"]}' if d.get("doi") else None,
                                  f'PMID {d["pmid"]}' if d.get("pmid") else None)
        if d.get("design"):
            yield "note", d["design"]
        if d.get("url") and not (d.get("doi") or d.get("pmid")):
            yield "note", d["url"]
        if d.get("status") in ("partial", "error", "empty"):
            yield "warning", {"partial": "Файл обработан частично.", "error": "Ошибка обработки файла.",
                              "empty": "При обработке утверждений не найдено."}[d["status"]]


def render_txt(data) -> str:
    """Generate UTF-8-ready text without Markdown markup."""
    lines = []
    for role, text in _blocks(data):
        if role in {"heading", "approved", "pending", "publication", "notice", "source"}:
            lines.append("")
        lines.append(_clean(text))
    return "\n".join(lines) + "\n"


def render_docx(data) -> bytes:
    """Generate a Word document in memory. All imported strings are plain text."""
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.text import WD_TAB_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    doc = Document()
    doc.core_properties.title = _clean(data["project"].get("title") or "Учебный черновик")[:240]
    doc.core_properties.author = _clean(data["project"].get("developer_org") or "Учебная группа")[:240]
    doc.core_properties.subject = "Учебный черновик для экспертной проверки"
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin, sec.right_margin = Mm(22), Mm(20)
    sec.top_margin, sec.bottom_margin = Mm(19), Mm(20)
    sec.footer_distance = Mm(10)
    normal = doc.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(11)
    normal.paragraph_format.widow_control = True
    ink, dim, black = "172F3D", "445B68", "000000"
    teal, amber = "00675E", "8A4805"
    # Font size, colour, bold, space before and after (pt), keep with next.
    styles = {
        "kicker": (10, teal, True, 0, 5, True),
        "title": (23, black, True, 0, 7, True),
        "meta": (11, ink, True, 0, 7, True),
        "notice": (10.5, amber, True, 0, 5, False),
        "note": (9.5, dim, False, 0, 4, False),
        "heading": (15, black, True, 14, 5, True),
        "empty": (10.5, dim, False, 0, 3, False),
        "approved": (10, teal, True, 8, 4, True),
        "pending": (10, amber, True, 8, 4, True),
        "statement": (11.5, ink, False, 0, 4, True),
        "criterion": (11.5, ink, False, 0, 4, False),
        "comment": (10.5, ink, False, 0, 4, False),
        "grade": (9.5, dim, True, 0, 3, False),
        "source": (9.5, teal, True, 3, 2, True),
        "quote": (10, dim, False, 0, 4, False),
        "warning": (10, amber, False, 2, 3, False),
        "publication": (10.5, ink, False, 7, 3, True),
        "identifier": (9.5, teal, False, 0, 2, False),
        "folio": (9, dim, False, 0, 0, False),
    }
    by_role = {}
    for role, (size, color, bold, before, after, keep) in styles.items():
        builtin = {"title": "Title", "heading": "Heading 1"}.get(role)
        style = doc.styles[builtin] if builtin else doc.styles.add_style("Draft " + role, WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = normal
        style.font.name, style.font.size = "Arial", Pt(size)
        style.font.color.rgb, style.font.bold = RGBColor.from_string(color), bold
        style.font.italic = role == "empty"
        style.font.underline = False
        fmt = style.paragraph_format
        fmt.space_before, fmt.space_after = Pt(before), Pt(after)
        fmt.line_spacing = 1.12
        fmt.keep_with_next = keep
        fmt.keep_together = role in {"heading", "title", "pending", "approved", "source", "publication"}
        if role in {"source", "quote"}:
            fmt.left_indent = Mm(5)
        for elem in style.element.xpath("./w:pPr/w:pBdr|./w:rPr/w:spacing"):
            elem.getparent().remove(elem)
        by_role[role] = style

    for role, text in _blocks(data):
        p = doc.add_paragraph(_clean(text), style=by_role[role])
        if role == "quote" and len(text) < 430:
            p.paragraph_format.keep_together = True

    footer = sec.footer.paragraphs[0]
    footer.style = by_role["folio"]
    footer.paragraph_format.tab_stops.add_tab_stop(Mm(167), WD_TAB_ALIGNMENT.RIGHT)
    footer.add_run("Учебный черновик   /   Только для экспертной проверки\t")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    result = BytesIO()
    doc.save(result)
    return result.getvalue()
