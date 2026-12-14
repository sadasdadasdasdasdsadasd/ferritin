"""Conservative, single-user processing: no record with a human decision is overwritten."""
import hashlib, json, re, time, uuid
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path
from itertools import combinations
import pymupdf as pdf
from models import ROOT,validate
from knowledge import infer,provenance
from chunks import make_chunks
from extract import extract,norm,quote_on,verify,nums,measurements,negatives,percentage_order

CORPUS=ROOT/'corpus'
REFERENCES={r['sha256']:r for file in ('guideline','articles') for r in json.loads((CORPUS/(file+'.json')).read_text('utf-8'))}
AVAILABLE=[r['filename'] for r in REFERENCES.values() if r['role']=='development']
PARAMS='population age action outcome conditions dosage timing thresholds limitations'.split()
DEFAULT=dict(title='Железодефицитная анемия',age='Взрослые',icd_codes=['D50.9'],developer_org='Учебная группа')
def now():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def uid(prefix):return prefix+'_'+uuid.uuid4().hex[:10]
def digest(x):return hashlib.sha256(x).hexdigest()
def key(*args):return digest(json.dumps(args,ensure_ascii=False).encode())[:12]
def get(ls,id):
    return next((r for r in ls if r['id']==id),None)
def make_project(meta=None):
    return dict(schema_version='1.2.0',llm_runs=[],project=dict(id=uid('p'),**(meta or DEFAULT)),documents=[],evidence_cards=[],recommendations=[],
                quality_criteria=[],conflicts=[],expert_edits=[],processing_report=dict(elapsed_seconds=0,requests=0,input_tokens=0,
                output_tokens=0,cost_usd=0,engine='Правила + модель триграмм 1.0',processed_pages=0,total_pages=0,errors=[],updated_at=now()))
def history(d,action,idx,before,after):
    d['expert_edits'].append(dict(at=now(),action=action,target_id=idx,before=deepcopy(before),after=deepcopy(after)))
def docsums(d):
    r=d['processing_report']
    r['processed_pages']=sum(len(a['processed_pages']) for a in d['documents'])
    r['total_pages']=sum(a['pages'] for a in d['documents'])
    r['errors']=[a['filename']+' — '+e for a in d['documents'] for e in a['errors']]
    for run in d.get("llm_runs",[]):
        r["errors"].extend(f"LLM · {run['model']} · {err}" for err in run["errors"])
    r['updated_at']=now()
def linked(d,r):
    ix={c['id']:c for c in d['evidence_cards']}
    return [ix[n] for n in r['evidence_ids']]
def criterion(d,r):
    return next((c for c in d['quality_criteria'] if c['recommendation_id']==r['id']),None)
def _numeric_context(text):
    """A set of bare numbers loses their signs, units and bindings."""
    text=norm(text).casefold().replace('−','-')
    units=r'мкг|μg|mcg|mg|мг|ml|мл|кг|kg|г|g|нг|ng|ммоль|mmol'
    bindings=re.findall(r'(\d+(?:[.,]\d+)?)\s*((?:'+units+r')(?:\s*/\s*\w+)?\b|%)',text)
    return (nums(text),negatives(text),measurements(text),percentage_order(text),
            re.findall(r'[≥≤<>]=?',text),
            [(n.replace(',','.'),u.replace(' ','')) for n,u in bindings])

def _merge_problem(cards):
    if len(cards)<2:return None
    for field in PARAMS+['direction','kind','section']:
        if len({norm(c.get(field)).casefold() for c in cards})>1:
            return 'Сначала сверьте группы, действия, результаты, условия и направление обеих карточек'
    for field in ('subject','predicate','object','intervention_type','kr_section'):
        if len({norm((c.get('knowledge') or {}).get(field)).casefold() for c in cards})>1:
            return 'Различаются триплеты или разделы. Проверьте карточки до объединения.'
    if len({norm(c['text']).casefold() for c in cards})>1:
        # Different claims can be in the same subsection with all semantic slots empty.
        if not all(norm(c.get('action')) and norm(c.get('outcome')) for c in cards):
            return 'Формулировки различаются. Перед объединением заполните действие и цель или результат каждой карточки.'
    for field in ('quote','text'):
        signature=_numeric_context(cards[0][field])
        if any(_numeric_context(c[field])!=signature for c in cards[1:]):
            return 'Различаются числовые значения, знаки или единицы измерения'
    return None

def revise(d,r):
    problems=[]
    cards=linked(d,r)
    for c in cards:
        c['status']=r['status']
        c['section']=r['section']
        c['issues']=verify(c,r['statement'],d['project']['age'])
        problems.extend(c['issues'])
    # Also check older merges and edits to a single card within a group.
    issue=_merge_problem(cards)
    if issue:problems.append(issue)
    r['issues']=list(dict.fromkeys(problems))
    if r['status']=='approved' and problems: raise ValueError('Нельзя подтвердить. '+' · '.join(r['issues']))
def same(c,b):
    if any((c.get('knowledge') or {}).get(k)!=(b.get('knowledge') or {}).get(k)
           for k in ('subject','predicate','object','intervention_type','kr_section')):return False
    return all(norm(c.get(k)).casefold()==norm(b.get(k)).casefold() for k in PARAMS+['kind','section','direction','text']) and _numeric_context(c['quote'])==_numeric_context(b['quote'])
def update_conflicts(d):
    pairs=[]
    # Only compare interventions in compatible populations. Show both claims, never arbitrate.
    for a,b in combinations(d['evidence_cards'],2):
        if 'rejected' in [a['status'],b['status']] or a['kind']!=b['kind']:continue
        if a['section']!=b['section'] or any(norm(a[x]).casefold()!=norm(b[x]).casefold()
                for x in ('age','population','conditions','limitations','outcome')): continue
        q=lambda c:re.sub(r'\b(не|рекомендуется|рекомендовано)\b|[^а-яa-z0-9]','',norm(c['action'] or c['text']).lower())
        if q(a)!=q(b) or not q(a): continue
        reason=None
        if {a['direction'],b['direction']}=={'positive','negative'}:
            reason='Разное направление рекомендаций при сходном действии'
        elif a['kind']=='recommendation' and any(a[k] and b[k] and a[k]!=b[k] for k in ('dosage','timing','thresholds')):
            reason='Отличаются доза, срок или порог. Проверьте условия и группу'
        if reason: pairs.append(dict(id='cf_'+key(a['id'],b['id']),evidence_ids=[a['id'],b['id']],reason=reason))
    d['conflicts']=pairs

def add_card(d,doc,page,source,raw,manual=False,*,reserved_id=None):
    cid=reserved_id or 'ev_'+key(doc['id'],page,source['quote'],source['text'])
    c=dict(**source,id=cid,document_id=doc['id'],page=page,quote_found=quote_on(source['quote'],raw),issues=[],status='pending')
    c['knowledge']={**infer(c,doc),**(c.get('knowledge') or {})}
    previous=get(d['evidence_cards'],cid)
    if previous:
        if same(c,previous):return None
        # A retry must not resurrect the original prediction as a second thesis
        # after an editor changed its text or parameters. A new endpoint is distinct.
        if not manual and any(old.get('id')==cid and old.get('quote')==c['quote'] and same(c,old)
                              for event in d['expert_edits'] for old in event['before'].get('cards',[])):
            return None
        # A single sentence can report different endpoints. Keep legacy IDs for the first.
        cid='ev_'+key(cid,[c.get(k) for k in PARAMS+['section','kind','direction']],
                      [c['knowledge'].get(k) for k in ('subject','predicate','object','intervention_type','kr_section')])
        if get(d['evidence_cards'],cid):return None
        c['id']=cid
    parent=None
    # Retain each citation and its PDF location even when the thesis can be collapsed.
    if not manual:
        for r in d['recommendations']:
            if r['status']=='pending' and r['statement']==c['text'] and r['evidence_ids'] and not any(e['target_id']==r['id'] for e in d['expert_edits']) and same(c,linked(d,r)[0]):
                parent=r
                break
    d['evidence_cards'].append(c)
    if parent:
        parent['evidence_ids'].append(cid)
    else:
        parent=dict(id='rec_'+key(cid),evidence_ids=[cid],section=c['section'],statement=c['text'],comment=None,
                    udd=None,uur=None,provenance='manual' if manual else 'auto',status='pending',origin='source',issues=[])
        d['recommendations'].append(parent)
    revise(d,parent)
    return parent

def biblio(data,filename):
    sha=digest(data)
    src=REFERENCES.get(sha,{})
    a={k:src.get(k) for k in ['title','year','journal','doi','pmid','design','url']}
    a.update(id='doc_'+sha[:14],filename=filename,sha256=sha,authors=src.get('authors',[]),pages=0,processed_pages=[],
             skipped_pages=[],status='error',errors=[])
    return a
def page_text(pdf_doc,index):
    """Remove only isolated folios near the margin confirmed on an adjacent page."""
    def folios(page):
        h=page.rect.height
        for x0,y0,x1,y1,label,*_ in page.get_text('blocks'):
            if (y1<h*.09 or y0>h*.91) and re.fullmatch(r'[0-9]{1,5}',label.strip()):
                yield (int(label),round(y0/h,2)),label
    page=pdf_doc[index]
    raw=page.get_text()
    for (number,pos),label in folios(page):
        for other in (index-1,index+1):
            if 0<=other<len(pdf_doc) and any(n-number==other-index and abs(p-pos)<.02
                                            for (n,p),_ in folios(pdf_doc[other])):
                # Avoid removing a matching number from the body of the page.
                if raw.count(label)==1: raw=raw.replace(label,'\n')
                break
    return raw

def process(d,data,filename):
    """Page failures are explicit. Never replace any existing evidence, even on retries."""
    started=time.monotonic()
    stats=d['processing_report']
    doc=biblio(data,filename)
    old=get(d['documents'],doc['id'])
    if old:doc['filename']=old['filename']
    matched=0
    try:
        with pdf.open(stream=data,filetype='pdf') as f:
            if not f.is_pdf or f.needs_pass or len(f)==0: raise ValueError('Требуется доступный PDF без пароля')
            doc['pages']=len(f)
            if len(f)>1500: raise ValueError('Превышен предел в 1500 страниц')
            first=f[0].get_text()
            if doc['sha256'] not in REFERENCES:
                title=f.metadata.get('title')
                if title and len(title.strip())>4:doc['title']=title[:420]
                doi=re.search(r'(?:doi(?:\.org/|\s*:\s*))(10\.\d{4,9}/[-._;()/:a-zA-Z0-9]+)',first,re.I)
                if doi:doc['doi']=doi[1].rstrip('.,;')
            context=first[:2000]
            if re.search(r'\b(?:18 years|adults? aged|aged 18)\b',norm(f[1].get_text() if len(f)>1 else first),re.I):
                context+=' adults'
            pages={}
            for n,p in enumerate(f,1):
                try:
                    raw=page_text(f,n-1)
                    if len(re.findall(r'[a-zA-Zа-яА-ЯёЁ]',raw))<12:
                        doc['errors'].append(f'С. {n}. Нет достаточного текстового слоя для анализа')
                        continue
                    pages[n]=norm(raw)
                    matches=list(extract(raw,context))
                    for obj in matches:
                        add_card(d,doc,n,obj,raw)
                        matched+=1
                    doc['processed_pages'].append(n)
                except Exception as e:
                    doc['errors'].append(f'С. {n}. Сбой обработки. {str(e)[:200]}')
            # A second rules pass adds only claims crossing a physical page break.
            # Page-local cards and their editorial IDs remain unchanged.
            done_pages=set(doc['processed_pages'])
            for window in make_chunks({n:t for n,t in pages.items() if n in done_pages}):
                if len(window.pages)<2:continue
                for obj in extract(window.text,context):
                    spans=window.locate(obj['quote'])
                    if len(spans)<2:continue
                    obj['source_spans']=spans
                    if add_card(d,doc,spans[0]['page'],obj,window.text):matched+=1
            if doc['processed_pages']:
                has_cards=matched or any(c['document_id']==doc['id'] for c in d['evidence_cards'])
                doc['status']='partial' if doc['errors'] else ('ok' if has_cards else 'empty')
    except Exception as e:
        doc['errors'].append('Невозможно обработать PDF. '+str(e)[:220])
    done=set(doc['processed_pages'])
    doc['skipped_pages']=[p for p in range(1,doc['pages']+1) if p not in done]
    if old:
        # Previous page results with editorial links may never be invalidated by a failed retry.
        preserved=set(old['processed_pages'])-done
        if preserved:
            doc['errors'].append('Результаты предыдущего прохода сохранены для страниц '+', '.join(map(str,sorted(preserved))))
            doc['processed_pages']=sorted(done|preserved)
            doc['pages']=old['pages']
            doc['skipped_pages']=[p for p in range(1,doc['pages']+1) if p not in done|preserved]
            doc['status']='partial'
        old.update(doc)
    else:d['documents'].append(doc)
    stats['elapsed_seconds']=round(stats['elapsed_seconds']+time.monotonic()-started,4)
    docsums(d)
    update_conflicts(d)
    return doc

def serialize(r,d):
    return deepcopy(dict(**r,cards=linked(d,r),criterion=criterion(d,r)))
def edit(d,patch):
    r=get(d['recommendations'],patch['id'])
    if not r:raise ValueError('Тезис не найден. Обновите страницу')
    before=serialize(r,d)
    for k in ['statement','comment','section','udd','uur','status']:
        if k in patch:r[k]=patch[k]
    for fields in patch.get('cards',[]):
        if fields['id'] not in r['evidence_ids']: raise ValueError('Чужая карточка')
        c=get(d['evidence_cards'],fields['id'])
        if c['id'] in patch.get('dismiss_reviews',[]):
            if not (r.get('comment') or '').strip():raise ValueError('Укажите обоснование решения в комментарии.')
            c.pop('review',None)
        if isinstance(fields.get('knowledge'),dict):
            c['knowledge']={**(c.get('knowledge') or {}),**fields['knowledge']}
        for k in PARAMS+['text','direction','kind']:
            if k in fields:c[k]=fields[k] or None
    if r['evidence_ids']:
        r['origin']='proposal' if any(x['kind']=='result' for x in linked(d,r)) and any(x['text']!=r['statement'] for x in linked(d,r)) and re.search(r'рекоменд|следует назначить',r['statement'],re.I) else 'source'
    revise(d,r)
    if 'criterion' in patch:
        d['quality_criteria']=[q for q in d['quality_criteria'] if q['recommendation_id']!=r['id']]
        if patch['criterion'] and patch['criterion'].strip():
            d['quality_criteria'].append(dict(id='qc_'+key(r['id']),recommendation_id=r['id'],text=patch['criterion'],status=patch.get('criterion_status','pending')))
    q=criterion(d,r)
    if q and r['status']=='rejected':
        q['status']='rejected'
    elif q and r['status']!='approved' and q['status']=='approved':
        q['status']='pending'
    r['provenance']='manual' if provenance(d,r)=='manual' else 'auto+expert_review'
    history(d,'Правка тезиса',r['id'],before,serialize(r,d))
    update_conflicts(d)
    return r

def merge(d,ids):
    items=[get(d['recommendations'],i) for i in dict.fromkeys(ids)]
    if len(items)<2 or not all(items): raise ValueError('Выберите минимум два тезиса')
    if any(not r['evidence_ids'] or r['status']=='rejected' for r in items): raise ValueError('Объединять можно только активные тезисы с источниками')
    if any(criterion(d,r) for r in items): raise ValueError('Сначала сохраните критерии отдельно и очистите их поля')
    cards=[c for r in items for c in linked(d,r)]
    issue=_merge_problem(cards)
    if issue:raise ValueError(issue)
    if (len({norm(r['statement']) for r in items})>1 and
        any(e['target_id']==r['id'] and e['before'].get('statement') not in (None,e['after'].get('statement'))
            for r in items for e in d['expert_edits'])):
        raise ValueError('Перед объединением согласуйте формулировки тезисов. Есть сохранённая правка текста.')
    r=items[0]
    before=deepcopy(items)
    r.update(evidence_ids=[c['id'] for c in cards],status='pending',udd=None,uur=None,
             comment=' · '.join(t['comment'] for t in items if t['comment']) or None)
    d['recommendations']=[a for a in d['recommendations'] if a not in items[1:]]
    revise(d,r)
    history(d,'Объединение',r['id'],dict(recommendations=before),r)
    update_conflicts(d)
