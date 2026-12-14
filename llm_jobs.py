"""Local, auditable second pass. A worker owns two private snapshots while running."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import json
import time

import pymupdf
from chunks import make_chunks
from extract import norm, quote_on
from logic import add_card, digest, docsums, get, now, uid, update_conflicts
from models import validate
import local_llm

MAX_CHARS = 2400
OVERLAP = 300
COUNTERS = ('input_tokens','output_tokens','requests')


def new_run(d, doc, first, last, model, model_digest):
    if not 1 <= first <= last <= doc['pages']:
        raise ValueError('Проверьте номера страниц PDF.')
    if not any(first <= page <= last for page in doc['processed_pages']):
        raise ValueError('В диапазоне нет обработанных страниц с текстовым слоем.')
    return dict(
        id=uid('run'), project_id=d['project']['id'], document_id=doc['id'],
        model=model, model_digest=model_digest, started_at=now(),
        prompt_sha256=digest(local_llm.PROMPT.encode('utf-8')),
        options=local_llm.OPTIONS.copy(), max_chars=MAX_CHARS, overlap=OVERLAP,
        first=first, last=last, status='running', total=0, done=0, added=0,
        duplicates=0, rejected=0, input_tokens=0, output_tokens=0,
        requests=0, elapsed_seconds=0, errors=[], skipped_pages=[], failed_chunks=[], card_ids=[])


def _prepare(d, src, job):
    doc = get(d['documents'], job['document_id'])
    valid = set(doc['processed_pages'])
    pages = {}
    with pymupdf.open(src) as pdf:
        for p in range(job['first'], job['last']+1):
            if p not in valid:
                continue
            try:
                page = norm(pdf[p-1].get_text())
                if page:
                    pages[p] = page
            except Exception:
                job['errors'].append(f'С. {p}. Не удалось повторно прочитать текст.')
    windows=pages
    if job.get('excerpt'):
        page=job['first']
        if not quote_on(job['excerpt'],pages.get(page,'')):
            raise ValueError('При повторной проверке фрагмент не найден.')
        windows={page:job['excerpt']}
    chunks = make_chunks(windows, job['max_chars'], job['overlap'])
    job['total'] = len(chunks)
    return pages, chunks


def _resolve(row, chunk, pages):
    parts = chunk.locate(row['quote'])
    if (not parts or ' '.join(s['quote'] for s in parts) != row['quote']
            or not all(quote_on(s['quote'],pages[s['page']]) for s in parts)):
        raise ValueError('Не удалось привязать цитату к тексту исходных страниц.')
    if len(parts) > 1:
        row['source_spans'] = parts
    return parts[0]['page']


def _equivalent(card, candidate, doc_id, page):
    if card['document_id'] != doc_id or card['page'] != page:
        return False
    # Overlapping windows may yield the same assertion with a trailing period.
    # A single quote can also report different endpoints. Do not discard these.
    canon=lambda text: norm(text).rstrip(' .').casefold()
    return (canon(card['quote']) == canon(candidate['quote'])
            and card['kind']==candidate['kind'] and card['direction']==candidate['direction']
            and (canon(card['text']) == canon(candidate['text']) or
                 (card['action'] and card['outcome'] and
                  all(card[k]==candidate[k] for k in ('action','outcome','age','population',
                                                       'conditions','dosage','timing','thresholds','limitations')))))


def include_pair(d, automatic, row, chunk, pages, job):
    page = _resolve(row,chunk,pages)
    doc_id=job['document_id']
    if any(_equivalent(c,row,doc_id,page) for c in automatic['evidence_cards']):
        job['duplicates']+=1
        return
    new_id=None
    for target in (automatic,d):
        doc=get(target['documents'],doc_id)
        r=add_card(target,doc,page,deepcopy(row),chunk.text)
        if r:
            new_id=r['evidence_ids'][-1]
            if doc['status']=='empty':
                doc['status']='ok'
    if new_id is None:
        job['duplicates']+=1
    else:
        job['added']+=1
        job['card_ids'].append(new_id)


def run(d, automatic, src:Path, job, folder:Path, checkpoint, cancelled):
    """Persist candidate-level diagnostics separately from the draft. Send text only to localhost."""
    started=time.monotonic()
    doc_id=job['document_id']
    targets=(d,automatic)
    prior=[deepcopy(b['processing_report']) for b in targets]
    for b in targets:
        b['schema_version']='1.1.0'
        b.setdefault('llm_runs',[]).append(job)
    requested=set(range(job['first'], job['last']+1))
    pages,chunks={},[]
    def save():
        # Only consider a page fully visited after all of its windows succeeded.
        pending=set()
        for n,c in enumerate(chunks,1):
            if n > job['done'] or n in job['failed_chunks']:
                pending.update(c.pages)
        job['skipped_pages']=sorted((requested-set(pages)) | pending)
        job['elapsed_seconds']=round(time.monotonic()-started,3)
        for b,original in zip(targets,prior):
            rep=b['processing_report']
            for name in COUNTERS:
                rep[name]=original[name]+job[name]
            rep['elapsed_seconds']=round(original['elapsed_seconds']+job['elapsed_seconds'],4)
            rep['engine']='Правила + триграммы · последняя модель Ollama '+job['model']
            docsums(b)
            update_conflicts(b)
            validate(b)
        checkpoint(d,automatic,job)
    folder.mkdir(parents=True,exist_ok=True)
    pages,chunks=_prepare(d,src,job)
    bad_pages=sorted(requested-set(pages))
    if bad_pages:
        job['errors'].append('Нет пригодного текста на страницах '+', '.join(map(str,bad_pages)))
    save()
    log=folder/(job['id']+'.jsonl')
    with log.open('x',encoding='utf-8') as out:
        def record(payload):
            out.write(json.dumps(payload, ensure_ascii=False)+'\n')
            out.flush()
        record(dict(type='config',job=job,sha256=get(d['documents'],doc_id)['sha256'],
                    prompt=local_llm.PROMPT,format=local_llm._Batch.model_json_schema()))
        for n,chunk in enumerate(chunks,1):
            if cancelled():
                break
            reasons=[]
            audit=dict(type='chunk',index=n,pages=list(chunk.pages),text=chunk.text)
            values={}
            pref=f"Фрагмент {n} · с. {chunk.pages[0]}" + (f"–{chunk.pages[-1]}" if len(chunk.pages)>1 else "")
            t=time.monotonic()
            before=len(job['card_ids'])
            stop=False
            try:
                rows=local_llm.extract_local(chunk.text,job['model'],values,
                                             rejected=reasons,audit=audit)
                for row in rows:
                    try:
                        include_pair(d,automatic,row,chunk,pages,job)
                    except ValueError as exc:
                        reasons.append(str(exc))
            except ValueError as exc:
                job['failed_chunks'].append(n)
                job['errors'].append(f'{pref}. {exc}')
                # Abort on transport failures. Do not keep waiting on a dead server.
                stop='response' not in audit
                audit['error']=str(exc)
            for name in COUNTERS:
                job[name]+=values.get(name,0)
            job['rejected']+=len(reasons)
            job['errors'].extend(f'{pref}. {e}' for e in reasons)
            job['done']=n
            record(dict(**audit,stats=values,rejections=reasons,
                        seconds=round(time.monotonic()-t,3),card_ids=job['card_ids'][before:]))
            save()
            if stop:
                break
        if cancelled():
            job['status']='cancelled'
        elif job['done']==len(job['failed_chunks']):
            job['status']='failed'
        elif job['errors'] or job['skipped_pages']:
            job['status']='partial'
        else:
            job['status']='completed'
        save()
        record(dict(type='summary',job=job))
