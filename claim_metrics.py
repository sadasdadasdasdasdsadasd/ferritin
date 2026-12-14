"""Conservative evidence matching, explicit adjudication and page-level audit."""
from collections import Counter, defaultdict, deque
import hashlib
import json
from pathlib import Path
import re

import pymupdf

from extract import neg, norm, quote_on
from knowledge import infer
from logic import PARAMS, page_text
from models import Export, SECTIONS, validate

# Source identity and the clinical claim are different. Keep the sentence, too:
# an otherwise perfectly filled form can still make the opposite assertion.
FIELDS = ('kind', 'direction', *PARAMS, 'text')
TRIPLE = ('subject', 'predicate', 'object')
DIRECTIONS = ('positive', 'negative', 'conditional', 'descriptive')


def normalized(value):
    s = norm(value)
    return re.sub(r'(?<=\d),(?=\d)', '.', s).replace('−', '-').replace('≤', '<=').replace('≥', '>=')


def clinical(card):
    values = {k: normalized(card.get(k)) for k in FIELDS}
    # Pre-1.2 exports did not have a triplet. Use the same defaults as migration.
    triple = card.get('knowledge') or infer(card, {})
    for key in TRIPLE:
        values[key] = normalized(triple.get(key))
    return values


def location(card):
    return tuple((part['page'], norm(part['quote'])) for part in card.get('source_spans') or [card])


def strict_key(sha, card):
    return (sha, location(card), *clinical(card).values())


def measures(tp, n_gold, n_pred):
    """With no references in a category there is no evidence for a quality score."""
    return dict(gold=n_gold, predicted=n_pred, tp=tp, fp=n_pred-tp, fn=n_gold-tp,
                precision=tp/n_pred if n_gold and n_pred else None,
                recall=tp/n_gold if n_gold else None,
                f1=2*tp/(n_gold+n_pred) if n_gold else None)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _audit_sources(project, directory):
    """Only open matching local PDFs, never a path supplied by an uploaded JSON."""
    grouped = defaultdict(list)
    for c in project['evidence_cards']:
        if c['status'] != 'rejected':
            grouped[c['document_id']].append(c)
    if directory is None:
        return {c['id']: c['quote_found'] for cards in grouped.values() for c in cards}
    directory = Path(directory)
    if not directory.is_dir():
        raise ValueError('Папка для проверки PDF не найдена.')
    paths = {p.name: p for p in directory.iterdir()
             if not p.is_symlink() and p.is_file() and p.suffix.lower() == '.pdf'}
    found = {}
    for doc in project['documents']:
        cards = grouped[doc['id']]
        if not cards:
            continue
        # The application stores <sha>.pdf, standalone evaluations use original names.
        pdf = paths.get(doc['sha256']+'.pdf') or paths.get(doc['filename'])
        if not pdf or _sha(data := pdf.read_bytes()) != doc['sha256']:
            raise ValueError('Нет исходного PDF с указанной суммой SHA-256 — '+doc['filename'])
        pages = {n for c in cards for n, _ in location(c)}
        with pymupdf.open(stream=data, filetype='pdf') as handle:
            if len(handle) != doc['pages']:
                raise ValueError('Расходится число страниц PDF.')
            texts = {n: norm(page_text(handle, n-1)) for n in pages}
        for c in cards:
            found[c['id']] = all(quote_on(q, texts[n]) for n, q in location(c))
    return found


def _brief(card, docs):
    return dict(id=card['id'], filename=docs[card['document_id']]['filename'], page=card['page'])


def _capsule(project):
    payload = json.dumps(project, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return _sha(payload.encode('utf-8'))


def review_template(gold, predictions):
    return dict(gold_sha256=_capsule(gold), predictions_sha256=_capsule(predictions),
                pairs=[], support={})


def _protected(card):
    # Manual alignment may explain wording, but must not waive a changed dose,
    # time, threshold, restriction, sign, unit, population or polarity.
    values = clinical(card)
    fixed = ('kind','direction','population','age','conditions','dosage','timing',
             'thresholds','limitations','predicate')
    signature = [values[k] for k in fixed]
    for k in ('action', 'outcome', 'text', 'subject', 'object'):
        s = values[k]
        signature.append((neg(s), re.findall(r'(?:[<>]=?|=|±)?\s*[+\-]?\d+(?:\.\d+)?(?:\s*(?:%|[a-zA-Zа-яА-Яμµ]+(?:/[a-zA-Zа-яА-Яμµ]+)?))?', s)))
    return signature


def _read_review(review, template, gold, pred, doc_sha, verified):
    if review is None:
        return {}, {}
    if not isinstance(review,dict) or set(review) != set(template) or any(
        review[k] != template[k] for k in ('gold_sha256','predictions_sha256')):
        raise ValueError('Сверка не относится к этим двум снимкам. Создайте новый шаблон.')
    support = review['support']
    if not isinstance(support, dict) or any(k not in pred or type(v) is not bool
                                             for k,v in support.items()):
        raise ValueError('Проверка смысла требует ID извлечённой карточки и true/false.')
    if not isinstance(review['pairs'],list):
        raise ValueError('Ожидается список pairs.')
    pairs, used = {}, set()
    for item in review['pairs']:
        if not isinstance(item,dict) or any(not isinstance(item.get(k),str) or not item[k].strip()
                                             for k in ('gold_id','prediction_id','reason')):
            raise ValueError('Для ручного сопоставления нужны два ID и обоснование.')
        g, p = item['gold_id'], item['prediction_id']
        if g not in gold or p not in pred or p in pairs or g in used:
            raise ValueError('Недопустимое или повторное ручное сопоставление.')
        if (doc_sha(gold[g], True) != doc_sha(pred[p], False) or not verified[p]
                or support.get(p) is not True or _protected(gold[g]) != _protected(pred[p])):
            raise ValueError('Различаются защищённые поля либо не подтверждены цитата и смысл — '+p)
        used.add(g)
        pairs[p] = g
    return pairs, support


def compare_projects(gold, predictions, *, pdf_dir=None, review=None):
    """Align once across the corpus, then slice that fixed alignment by category."""
    for project in (gold, predictions):
        Export.model_validate(project, strict=True)
        validate(project)
    gdocs, pdocs = ({d['id']: d for d in pr['documents']} for pr in (gold,predictions))
    def corpus(docs):
        return Counter((d['sha256'], d['pages']) for d in docs.values())
    if not gdocs or corpus(gdocs) != corpus(pdocs):
        raise ValueError('Для сравнения нужны одинаковые PDF в обоих проектах.')
    if gold['project']['age'] != predictions['project']['age']:
        raise ValueError('Возрастные группы проектов различаются.')
    if any(c['status']=='pending' for c in gold['evidence_cards']):
        raise ValueError('В эталоне остались карточки на проверке. Подтвердите или отклоните каждую.')
    refs, pred = ({c['id']:c for c in pr['evidence_cards'] if c['status']!='rejected'}
                  for pr in (gold,predictions))
    if not refs:
        raise ValueError('В эталоне нет подтверждённых карточек.')
    def doc_sha(card, reference):
        return (gdocs if reference else pdocs)[card['document_id']]['sha256']
    if not all(_audit_sources(gold,pdf_dir).values()):
        raise ValueError('В эталоне есть цитаты, которые не удалось подтвердить в PDF.')
    verified = _audit_sources(predictions,pdf_dir)
    template = review_template(gold,predictions)
    paired, support = _read_review(review,template,refs,pred,doc_sha,verified)
    manual = set(paired)
    used = set(paired.values())
    remaining = defaultdict(deque)
    anchors = defaultdict(list)
    for g,c in refs.items():
        sha = doc_sha(c,True)
        anchors[sha, location(c)].append(g)
        if g not in used:
            remaining[strict_key(sha,c)].append(g)
    for p,c in pred.items():
        if p in paired or not verified[p] or support.get(p) is False:
            continue
        candidates = remaining.get(strict_key(doc_sha(c,False),c))
        if candidates:
            paired[p] = candidates.popleft()
            used.add(paired[p])

    def grouped(key, values):
        expected = Counter(c[key] for c in refs.values())
        observed = Counter(c[key] for c in pred.values())
        correct = Counter(refs[g][key] for p,g in paired.items() if refs[g][key] == pred[p][key])
        return {k:measures(correct[k],expected[k],observed[k]) for k in values}

    def why(p,c):
        ids = anchors.get((doc_sha(c,False),location(c)),[])
        info = _brief(c,pdocs)
        diffs = []
        if not verified[p]:
            diffs.append('quote')
        if support.get(p) is False:
            diffs.append('unsupported')
        if ids:
            actual = clinical(c)
            def differences(g):
                return [k for k,v in clinical(refs[g]).items() if v!=actual[k]]
            candidate = min(ids,key=lambda g:len(differences(g)))
            info['candidate_gold_id'] = candidate
            diffs.extend(differences(candidate))
        else:
            diffs.append('source_location')
        return dict(**info, differences=diffs or ['duplicate'])

    # The same claim in another paper has a different source. Report only
    # additional copies at a single location beyond the reference multiplicity.
    expected_counts = Counter(strict_key(doc_sha(c,True),c) for c in refs.values())
    observed_counts = Counter(strict_key(doc_sha(c,False),c) for c in pred.values())
    duplicates = sum(max(0,n-max(1,expected_counts[k])) for k,n in observed_counts.items())
    total = len(pred)
    found = sum(verified.values())
    pages = sum(d['pages'] for d in pdocs.values())
    read = sum(len(d['processed_pages']) for d in pdocs.values())
    analysis = predictions['processing_report']
    return dict(
        **measures(len(paired),len(refs),total),
        mode='with_manual_review' if review else 'strict',
        review_template=template, review=review,
        by_section=grouped('section',SECTIONS),
        by_direction=grouped('direction',DIRECTIONS),
        matches=[dict(gold_id=g,prediction_id=p,manual=p in manual,
                      section_correct=refs[g]['section']==pred[p]['section']) for p,g in paired.items()],
        unmatched_gold=[_brief(c,gdocs) for g,c in refs.items() if g not in used],
        unmatched_predictions=[why(p,c) for p,c in pred.items() if p not in paired],
        citations=dict(found=found,total=total,rate=found/total if total else None,
                       method='pdf' if pdf_dir else 'export_flag',
                       missing_ids=[p for p,ok in verified.items() if not ok]),
        meaning=dict(checked=len(support),supported=sum(support.values()),
                     rate=sum(support.values())/len(support) if support else None),
        exact_duplicates=dict(count=duplicates,rate=duplicates/total if total else None),
        coverage=dict(processed=read,total=pages,rate=read/pages if pages else None,
                      documents=[{k:d[k] for k in ('filename','status','skipped_pages')} for d in pdocs.values()]),
        resources={k:analysis[k] for k in ('requests','input_tokens','output_tokens','elapsed_seconds','cost_usd')},
        runs=[{k:run.get(k) for k in ('id','model','status','first','last','failed_chunks','skipped_pages')}
              for run in predictions.get('llm_runs',[])],
        prediction_edits=len(predictions['expert_edits']))
