"""Reproducible, offline boundary regression; no network or private input."""
import argparse
from collections import Counter
import json
from pathlib import Path
import time

import pymupdf

from extract import extract, norm
from logic import make_project, process
from claim_metrics import compare_projects, strict_key


def score(expected, observed):
    """Match duplicate claims one-to-one, preserving page and direction."""
    gold, predicted = Counter(expected), Counter(observed)
    tp = sum((gold & predicted).values())
    fp, fn = len(observed) - tp, len(expected) - tp
    return dict(tp=tp, fp=fp, fn=fn, precision=tp/(tp+fp) if tp+fp else None,
                recall=tp/(tp+fn) if tp+fn else None,
                f1=2*tp/(2*tp+fp+fn) if tp+fp+fn else None)


def identifiers(project):
    """Strict comparison of the extracted content, not just the PDF anchor."""
    docs = {d['id']:d['sha256'] for d in project['documents']}
    return [(strict_key(docs[c['document_id']], c), c['section'], c.get('quote_found'))
            for c in project['evidence_cards'] if c['status'] != 'rejected']


def _boundary_identifiers(project):
    """The synthetic experiment isolates page boundary recovery only."""
    docs = {d['id']:d['sha256'] for d in project['documents']}
    return [(docs[c['document_id']], norm(c['quote']), c['kind'], c['direction'], c['section'],
             tuple(x['page'] for x in c.get('source_spans') or [c]))
            for c in project['evidence_cards'] if c['status']!='rejected']


def fixture(pages, folio=None):
    with pymupdf.open() as pdf:
        for i, content in enumerate(pages):
            p = pdf.new_page()
            if folio == 'top':
                p.insert_text((265, 22), str(21+i))
            if p.insert_textbox((45, 145, 550, 690), content, fontsize=11)<0:
                raise ValueError('Fixture does not fit on page')
            if folio == 'bottom':
                p.insert_text((265, 810), str(21+i))
        return pdf.tobytes()


def experiment():
    a='We recommend taking a detailed history'
    b='to find the cause of IDA.'
    cases = {
        'single': ([a+' '+b], None, [(1,)]),
        'split': ([a,b], None, [(1,2)]),
        'header': ([a,b], 'top', [(1,2)]),
        'footer': ([a,b], 'bottom', [(1,2)]),
        'repeat': ([a+' '+b,a+' '+b], None, [(1,), (2,)]),
        'gap': ([a,'',b], None, []),
        'unrelated': (['We recommend printing a blank worksheet.'], None, []),
    }
    gold, pdfs = [], {}
    for case,(pages,folio,positions) in cases.items():
        pdfs[case]=fixture(pages,folio)
        for span in positions:
            gold.append((case,a+' '+b[:-1],'recommendation','positive','2',span))
    result={'cases':len(cases),'claims':len(gold)}
    for mode in ('page_only','with_windows'):
        start=time.perf_counter()
        predictions=[]
        for case,data in pdfs.items():
            if mode=='page_only':
                with pymupdf.open(stream=data,filetype='pdf') as pdf:
                    for n,p in enumerate(pdf,1):
                        for c in extract(p.get_text()):
                            predictions.append((case,norm(c['quote']),c['kind'],c['direction'],c['section'],(n,)))
            else:
                d=make_project()
                process(d,data,case+'.pdf')
                predictions.extend((case,*row[1:]) for row in _boundary_identifiers(d))
        result[mode]=dict(**score(gold,predictions),elapsed_s=round(time.perf_counter()-start,5),
                          missed_cases=sorted({x[0] for x in Counter(gold)-Counter(predictions)}))
    return result


def challenge():
    """Perturb a *copy* of a fixed export. No reference labels or user data are written."""
    from copy import deepcopy
    from models import ROOT
    from logic import CORPUS

    # Freeze the source and metadata so the old comparator cannot use the answer.
    controls = [
        ('ev_5d80c498b90e','thresholds','Изменён порог',lambda s:s.replace('Ниже','Выше')),
        ('ev_4172fca1a371','timing','Изменён срок',lambda s:s.replace('До','После')),
        ('ev_50b6391960ea','age','Изменена возрастная группа',lambda s:'Дети'),
        ('ev_2b9cee1ce096','conditions','Изменено условие',lambda s:s.replace(' или ',' и ')),
        ('ev_23652a739a20','text','Потеряно отрицание в тексте',lambda s:s.replace(' не откладывать',' откладывать')),
        ('ev_172fb3eceb8a','dosage','Добавлена отсутствующая доза',lambda s:'9999 мг'),
        ('ev_4b447bff03f9','limitations','Потеряно исключение',lambda s:None),
        ('ev_1008eb433953','text','Переставлены группы исследования',
         lambda s:s.replace('группе IIM','группе A').replace('группе IS','группе IIM').replace('группе A','группе IS')),
    ]
    reference = json.loads((ROOT/'examples'/'automatic.json').read_text('utf-8'))
    changed = deepcopy(reference)
    # These statuses are for the in-memory mechanical test only.
    for item in reference['evidence_cards'] + reference['recommendations']:
        item['status']='approved'
    cards = {c['id']:c for c in changed['evidence_cards']}
    for cid,field,_,transform in controls:
        c=cards.get(cid)
        if not c or transform(c[field])==c[field]:
            raise ValueError('Изменилась контрольная выборка. Сверьте examples/automatic.json.')
        c[field]=transform(c[field])
    old=score(_boundary_identifiers(reference),_boundary_identifiers(changed))
    result=compare_projects(reference,changed,pdf_dir=CORPUS)
    mismatches={c['id']:c['differences'] for c in result['unmatched_predictions']}
    cases=[dict(id=cid, page=cards[cid]['page'], field=k, label=label,
                detected=k in mismatches.get(cid,[])) for cid,k,label,_ in controls]
    return dict(scope='controlled_mutations_only', clinical_accuracy=None,
                total=len(cards), mutations=len(controls), old_detected=old['fn'],
                detected=sum(case['detected'] for case in cases),
                unchanged_flagged=len(mismatches.keys()-{case['id'] for case in cases}),
                citations=result['citations'], cases=cases)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument('--challenge',action='store_true',help='Контрольные искажения на демонстрационной копии')
    modes.add_argument('--compare',nargs=2,type=Path,metavar=('GOLD','PREDICTIONS'),
                        help='Two Ferritin JSON exports for the same PDFs, gold first')
    parser.add_argument('--review',type=Path,help='Файл ручной сверки двух снимков')
    parser.add_argument('--pdf-dir',type=Path,help='Папка с исходными PDF для сверки цитат')
    args=parser.parse_args()
    if args.compare:
        try:
            gold,pred=[json.loads(path.read_text(encoding='utf-8-sig')) for path in args.compare]
            review=json.loads(args.review.read_text(encoding='utf-8-sig')) if args.review else None
            report=compare_projects(gold,pred,pdf_dir=args.pdf_dir,review=review)
        except (OSError,ValueError,KeyError,TypeError) as exc:
            parser.error(str(exc))
    elif args.review or args.pdf_dir:
        parser.error('Для этих параметров укажите --compare GOLD PREDICTIONS')
    else:
        report=challenge() if args.challenge else experiment()
    print(json.dumps(report,indent=2,ensure_ascii=False))
