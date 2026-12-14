"""Reproducible, offline boundary regression; no network or private input."""
import argparse
from collections import Counter
import json
from pathlib import Path
import time

import pymupdf

from extract import extract, norm
from logic import make_project, process


def score(expected, observed):
    """Match duplicate claims one-to-one, preserving page and direction."""
    gold, predicted = Counter(expected), Counter(observed)
    tp = sum((gold & predicted).values())
    fp, fn = len(observed) - tp, len(expected) - tp
    return dict(tp=tp, fp=fp, fn=fn, precision=tp/(tp+fp) if tp+fp else None,
                recall=tp/(tp+fn) if tp+fn else None,
                f1=2*tp/(2*tp+fp+fn) if tp+fp+fn else None)


def identifiers(project):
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
                predictions.extend((case,*row[1:]) for row in identifiers(d))
        result[mode]=dict(**score(gold,predictions),elapsed_s=round(time.perf_counter()-start,5),
                          missed_cases=sorted({x[0] for x in Counter(gold)-Counter(predictions)}))
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compare',nargs=2,type=Path,metavar=('GOLD','PREDICTIONS'),
                        help='Two Ferritin JSON exports for the same PDFs, gold first')
    args=parser.parse_args()
    if args.compare:
        gold,pred=[json.loads(path.read_text(encoding='utf-8')) for path in args.compare]
        if {d['sha256'] for d in gold['documents']}!={d['sha256'] for d in pred['documents']}:
            parser.error('Different documents')
        if any(c['status']=='pending' for c in gold['evidence_cards']):
            parser.error('Review all gold labels first')
        report=score(identifiers(gold),identifiers(pred))
    else:
        report=experiment()
    print(json.dumps(report,indent=2))
