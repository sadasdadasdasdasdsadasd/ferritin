"""Local, auditable second pass. A worker owns two private snapshots while running."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import json
import time

import pymupdf
from chunks import make_chunks
from extract import norm, quote_on
from logic import key, page_text, add_card, digest, docsums, get, now, uid, update_conflicts
from models import validate
import local_llm
import providers
from extract import fingerprint
from knowledge import infer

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
                page = norm(page_text(pdf,p-1))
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
            and all(canon(card.get(k))==canon(candidate.get(k)) for k in
                    ('action','outcome','age','population','conditions','dosage','timing',
                     'thresholds','limitations','section'))
            and all((card.get('knowledge') or {}).get(k)==(candidate.get('knowledge') or {}).get(k)
                    for k in ('subject','predicate','object','intervention_type','kr_section'))
            and (canon(card['text']) == canon(candidate['text']) or bool(card['action'] and card['outcome'])))


def include_pair(d, automatic, row, chunk, pages, job):
    page = _resolve(row,chunk,pages)
    doc_id=job['document_id']
    row['knowledge']={**infer(row,get(d['documents'],doc_id)),**(row.get('knowledge') or {})}
    duplicate=next((c for c in automatic['evidence_cards'] if _equivalent(c,row,doc_id,page)),None)
    if duplicate:
        if row.get('review'):
            # On repeated analysis only attach to identical, still unedited claims.
            from logic import revise
            for target in (automatic,d):
                prior=get(target['evidence_cards'],duplicate['id'])
                parent=next((r for r in target['recommendations'] if duplicate['id'] in r['evidence_ids']),None)
                if (prior and parent and parent['status']=='pending'
                        and not any(e['target_id']==parent['id'] for e in target['expert_edits'])
                        and fingerprint(prior,parent['statement'])==row['review']['fingerprint']):
                    prior['review']=deepcopy(row['review'])
                    revise(target,parent)
        job['duplicates']+=1
        return
    # A hand-added or subsequently edited card can occupy the normal ID in only one
    # snapshot. Reserve a common free identifier before mutating either snapshot.
    used={c['id'] for target in (automatic,d) for c in target['evidence_cards']}
    new_id='ev_'+key(doc_id,page,row['quote'],row['text'])
    while new_id in used:
        new_id='ev_'+key(new_id,fingerprint(row,row['text']))
    for target in (automatic,d):
        doc=get(target['documents'],doc_id)
        add_card(target,doc,page,deepcopy(row),chunk.text,reserved_id=new_id)
        if doc['status']=='empty':
            doc['status']='ok'
    job['added']+=1
    job['card_ids'].append(new_id)


def run(d, automatic, src:Path, job, folder:Path, checkpoint, cancelled):
    """Persist candidate-level diagnostics separately from the draft. API transport requires explicit consent at launch."""
    started=time.monotonic()
    for name,val in [('judge',None),('strategy','joint'),('usage',[]),('judged',0),('flagged',0)]:
        job.setdefault(name,val)
    doc_id=job['document_id']
    targets=(d,automatic)
    prior=[deepcopy(b['processing_report']) for b in targets]
    for b in targets:
        b['schema_version']='1.2.0'
        b.setdefault('llm_runs',[]).append(job)
    requested=set(range(job['first'], job['last']+1))
    pages,chunks={},[]
    incomplete_pages=set()
    def save():
        # Only consider a page fully visited after all of its windows succeeded.
        pending=incomplete_pages.copy()
        for n,c in enumerate(chunks,1):
            if n > job['done'] or n in job['failed_chunks']:
                pending.update(c.pages)
        job['skipped_pages']=sorted((requested-set(pages)) | pending)
        job['elapsed_seconds']=round(time.monotonic()-started,3)
        for b,original in zip(targets,prior):
            rep=b['processing_report']
            if not job.get('cost_known',True): rep['cost_usd']=None
            for name in COUNTERS:
                rep[name]=original[name]+job[name]
            rep['elapsed_seconds']=round(original['elapsed_seconds']+job['elapsed_seconds'],4)
            rep['engine']='Правила + триграммы · последняя модель '+job['model']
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
                    prompt=local_llm.PROMPT,judge_prompt=providers.JUDGE,router_prompt=providers.ROUTER,format=local_llm._Batch.model_json_schema()))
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
            interrupted=None
            try:
                rows=local_llm.extract_local(chunk.text,job['model'],values,
                                             rejected=reasons,audit=audit)
                for row in rows:
                    try:
                        # Finish local work on a response already paid for. Cancellation
                        # blocks the next model call, not saving the current result.
                        _resolve(row,chunk,pages)
                        row['routing']='Совместно с извлечением'
                        if job['strategy']=='separate':
                            if cancelled():
                                interrupted='классификацией'
                                break
                            try:
                                res=providers.inspect_claim(row,job['model'],values,judge=False)
                            except ValueError as exc:
                                incomplete_pages.update(chunk.pages)
                                reasons.append('Классификация. '+str(exc))
                                continue
                            row['section']=res['section']
                            row['routing']='Отдельный проход: '+res['reason']
                        row['knowledge']={**infer(row,get(d['documents'],doc_id)),**(row.get('knowledge') or {})}
                        if job['judge']:
                            if cancelled():
                                interrupted='проверкой модели-судьи'
                                break
                            try:
                                verdict=providers.inspect_claim(row,job['judge'],values,judge=True)
                                job['judged']+=1
                            except ValueError as exc:
                                incomplete_pages.update(chunk.pages)
                                verdict=dict(verdict='error',reason=str(exc))
                                job['errors'].append(pref+'. Судья: '+str(exc))
                            if verdict['verdict']!='supported':job['flagged']+=1
                            row['review']=dict(**verdict,model=job['judge'],fingerprint=fingerprint(row,row['text']))
                        audit.setdefault('checks',[]).append(dict(routing=row['routing'],review=row.get('review')))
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
            job['usage'].append(dict(chunk=n,pages=list(chunk.pages),chars=len(chunk.text),
                                     **{k:values.get(k,0) for k in COUNTERS}))
            job['rejected']+=len(reasons)
            job['errors'].extend(f'{pref}. {e}' for e in reasons)
            if interrupted:
                audit['error']='Остановлено перед '+interrupted+'. Обработка фрагмента не завершена.'
                job['errors'].append(pref+'. '+audit['error'])
                job['failed_chunks'].append(n)
                stop=True
            else:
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
