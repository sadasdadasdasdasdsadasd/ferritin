"""Локальное однопользовательское приложение. Запуск: python app.py"""
import argparse, json, os, threading, webbrowser, re, time
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import FastAPI, Request, UploadFile, Form
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware
import pymupdf as pdf
import uvicorn
from models import CODES,SECTIONS,ROOT,ProjectInput,validate,Fields
from logic import (process,AVAILABLE,CORPUS,digest,make_project,get,edit,merge,history,
                   uid,revise,add_card,update_conflicts,REFERENCES)
import knowledge
from extract import norm,quote_on,card
from exporter import render_txt,render_docx
from claim_metrics import compare_projects

app=FastAPI(title='Ферритин',docs_url=None,redoc_url=None)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['localhost','127.0.0.1','testserver'])
DATA=Path(os.environ.get('FERRITIN_DATA',ROOT/'storage'))
MODEL=None
lock=threading.RLock()
def encode(d):return json.dumps(d,ensure_ascii=False,indent=2).encode()
def read(p):return json.loads(p.read_text('utf-8'))
def write(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix('.part')
    tmp.write_bytes(data)
    tmp.replace(p)
def bundle_path(idx):
    if not re.fullmatch('p_[0-9a-f]{10}',idx):raise ValueError('Неизвестный проект')
    return DATA/(idx+'.json')
def persist(d,auto):
    knowledge.migrate(d)
    knowledge.migrate(auto)
    idx=d['project']['id']
    write(bundle_path(idx),encode(dict(project=validate(d),automatic=validate(auto))))
    write(DATA/'current',idx.encode())
def demo():
    d=read(ROOT/'examples/project.json')
    auto=read(ROOT/'examples/automatic.json')
    d['project']['id']=auto['project']['id']=uid('p')
    for doc in d['documents']:
        b=(CORPUS/doc['filename']).read_bytes()
        if digest(b)!=doc['sha256']:raise ValueError('Изменился демонстрационный PDF')
        write(DATA/(doc['sha256']+'.pdf'),b)
    persist(d,auto)
def recordings():
    files=sorted((ROOT/'examples'/'llm').glob('*_live.json'))
    items=[]
    for p in files:
        d=read(p)
        model=d['llm_runs'][-1]['model']
        items.append({'name':p.stem,'title':d['project']['title']+' · '+model})
    return sorted(items,key=lambda item:item['name']!='demo_live')

def open_recording(name):
    if name not in [item['name'] for item in recordings()]:
        raise ValueError('Пример отсутствует в этой поставке.')
    raw=read(ROOT/'examples'/'llm'/(name+'.json'))
    validate(raw)
    new_id=uid('p')
    raw['project']['id']=new_id
    for r in raw['llm_runs']:
        r['project_id']=new_id
    for doc in raw['documents']:
        file=Path(doc['filename']).name
        if file not in AVAILABLE+['implicit_ru.pdf']:raise ValueError('Нет учебного PDF')
        path=CORPUS/file if file in AVAILABLE else ROOT/'examples'/file
        b=path.read_bytes()
        if doc['sha256']!=digest(b):raise ValueError('Изменился PDF из примера')
        write(DATA/(doc['sha256']+'.pdf'),b)
    persist(raw,deepcopy(raw))

def load():
    if not (DATA/'current').exists():demo()
    x=read(bundle_path((DATA/'current').read_text()))
    interrupted=False
    for b in x.values():
        b.setdefault('llm_runs',[])
        knowledge.migrate(b)
        for r in b['llm_runs']:
            if r['status']=='running' and (not current_job or current_job['id']!=r['id']):
                interrupted=True
                r['status']='partial' if r['done'] else 'failed'
                r['errors'].append('Сервер перезапущен. Сохранены результаты до последней контрольной точки.')
    if interrupted:persist(x['project'],x['automatic'])
    return x['project'],x['automatic']
def state():
    d,_=load()
    projects=[]
    for p in sorted(DATA.glob('p_*.json'),key=lambda p:-p.stat().st_mtime):
        x=read(p)['project']['project']
        projects.append(dict(id=x['id'],title=x['title']))
    try:
        projections=knowledge.project_kr(d)
        summary={'evidence':len(projections['kr']['evidence_units']),
                 'theses':len(projections['kr']['recommendation_theses']),
                 'flat':len(projections['flat']), 'gaps':len(projections['gaps'])}
    except ValueError as exc:
        summary={'error':str(exc)}
    return dict(**d,ontology=dict(sections=knowledge.SECTIONS,designs=knowledge.DESIGNS,
                methods=knowledge.METHODS,summary=summary),projects=projects,codes=CODES,sections=SECTIONS,available=AVAILABLE,recordings=recordings())
def require(obj):
    if obj is None:raise ValueError('Объект не найден. Обновите проект')
    return obj
def source(d,idx):
    doc=require(get(d['documents'],idx))
    p=DATA/(doc['sha256']+'.pdf')
    if not p.exists() or digest(p.read_bytes())!=doc['sha256']:raise ValueError('PDF не найден или изменён')
    return p
def page_data(d,idx,n,image=False):
    doc=require(get(d['documents'],idx))
    if n<1 or n>doc['pages']:raise ValueError('Неверный номер страницы')
    with pdf.open(source(d,idx)) as f:
        p=f[n-1]
        if image:
            ratio=min(2.4,2000/max(p.rect.width,p.rect.height,1))
            return p.get_pixmap(matrix=pdf.Matrix(ratio,ratio)).tobytes('png')
        return norm(p.get_text())

@app.middleware('http')
async def local_only(request:Request,call_next):
    origin=request.headers.get('origin')
    if request.method=='POST' and origin and urlsplit(origin).netloc!=request.headers.get('host'):
        return JSONResponse({'detail':'Используйте локальную страницу приложения'},403)
    r=await call_next(request)
    r.headers['Cache-Control']='no-store'
    r.headers['X-Content-Type-Options']='nosniff'
    r.headers['X-Frame-Options']='DENY'
    return r
@app.exception_handler(ValueError)
@app.exception_handler(KeyError)
@app.exception_handler(RequestValidationError)
async def problem(request,exc):
    msg='Проверьте поля формы'
    if isinstance(exc,ValidationError):msg+=' — '+str(exc.errors()[0]['loc'])
    elif isinstance(exc,ValueError):msg=str(exc)
    return JSONResponse({'detail':msg},422)
@app.get('/')
def index():return FileResponse(ROOT/'assets/index.html')
app.mount('/assets',StaticFiles(directory=ROOT/'assets'),name='assets')
@app.get('/api/state')
def api_state():
    with lock:return state()
@app.get('/api/page/{idx}/{n}')
def api_page(idx:str,n:int):
    with lock:return Response(page_data(load()[0],idx,n,True),media_type='image/png')
@app.get('/api/text/{idx}/{n}')
def api_text(idx:str,n:int):
    with lock:return dict(text=page_data(load()[0],idx,n))
@app.get('/api/pdf/{idx}')
def api_pdf(idx:str):
    with lock:return FileResponse(source(load()[0],idx),media_type='application/pdf')
@app.get('/api/evaluate/demo')
def demo_evaluation():
    from evaluate import challenge
    return challenge()

@app.post('/api/evaluate')
def api_evaluate(gold:UploadFile,project_id:str=Form(...)):
    """Read an independent reference without importing it or changing the active project."""
    limit = 16 * 1024 * 1024
    data = gold.file.read(limit+1)
    if len(data)>limit:
        raise ValueError('Эталон превышает 16 МиБ.')
    try:
        reference = json.loads(data.decode('utf-8-sig'))
    except (ValueError,RecursionError):
        raise ValueError('Выберите полный JSON проверенного проекта в кодировке UTF-8.')
    with lock:
        ensure_idle()
        current,automatic = load()
        if project_id != current['project']['id']:
            raise ValueError('Выбран другой проект. Обновите страницу.')
        try:
            return compare_projects(reference,automatic,pdf_dir=DATA)
        except ValidationError as exc:
            raise ValueError('Нужен полный JSON проекта «Ферритин». Проверьте формат эталона.') from exc

@app.get('/api/export/{ext}')
def api_export(ext:str):
    with lock:d,auto=load()
    validate(d)
    if ext=='docx':
        body,mt=render_docx(d),'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    elif ext=='txt':body,mt=render_txt(d).encode(),'text/plain'
    elif ext in ('auto','json'):body,mt=encode(auto if ext=='auto' else d),'application/json'
    elif ext in ('kr','flat','gaps'):
        body,mt=encode(knowledge.project_kr(d)[ext]),'application/json'
        ext+='.json'
    else:raise ValueError('Формат не поддерживается')
    name='automatic.json' if ext=='auto' else 'ferritin.'+ext
    return Response(body,media_type=mt,headers={'Content-Disposition':'attachment; filename="'+name+'"'})

def add(d,auto,b,name):
    write(DATA/(digest(b)+'.pdf'),b)
    if not d['expert_edits']:
        process(d,b,name)
        auto.clear()
        auto.update(deepcopy(d))
    else:
        # Save every first automatic run separately. On an edited project, only
        # new, stable evidence IDs may be added. No second model request.
        clean=deepcopy(auto)
        process(clean,b,name)
        old={c['id'] for c in auto['evidence_cards']}
        for doc in clean['documents']:
            prior=get(d['documents'],doc['id'])
            if prior:prior.update(deepcopy(doc))
            else:d['documents'].append(deepcopy(doc))
        for c in clean['evidence_cards']:
            if c['id'] not in old:
                raw=' '.join(page_data(d,c['document_id'],s['page']) for s in (c.get('source_spans') or [c]))
                obj={k:v for k,v in c.items() if k not in ('id','document_id','status','issues','page','quote_found')}
                add_card(d,get(d['documents'],c['document_id']),c['page'],obj,raw)
        d['processing_report']=deepcopy(clean['processing_report'])
        update_conflicts(d)
        auto.clear()
        auto.update(clean)

# A local application has one active project. Changes are blocked only while
# a worker owns snapshots. Reads, exports and cancellation stay available.
import llm_jobs
import providers
from typing import Literal
import local_llm
from logic import DEFAULT
from pydantic import BaseModel, ConfigDict

class Selection(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    project_id:str
    model:str
    strategy:Literal['joint','separate']='joint'
    judge:str|None=None
    consent:bool=False

class PageRange(Selection):
    excerpt:str|None=None
    document_id:str
    first:int
    last:int

current_job=None
job_started=0
stop_event=threading.Event()

def ensure_idle():
    if current_job and current_job['status']=='running':
        raise ValueError('Дождитесь завершения анализа или остановите его.')

def _checkpoint(d,automatic,job):
    global current_job
    with lock:
        if not current_job or current_job['id']!=job['id']:
            raise ValueError('Прогон больше не активен.')
        persist(d,automatic)
        current_job=deepcopy(job)

def _worker(d,automatic,src,job,folder,event):
    global current_job
    try:
        llm_jobs.run(d,automatic,src,job,folder,_checkpoint,event.is_set)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        with lock:
            if not current_job or current_job['id']!=job['id']:return
            last=deepcopy(current_job)
            last['status']='partial' if last['done'] else 'failed'
            last['errors'].append('Анализ прерван. Проверьте PDF и доступ к папке проекта. '+type(exc).__name__)
            current_job=last
            # Never overwrite the last saved checkpoint with an inconsistent snapshot.
            pair=read(bundle_path(last['project_id']))
            for b in pair.values():
                b['llm_runs']=[r for r in b.get('llm_runs',[]) if r['id']!=last['id']]+[last]
            persist(pair['project'],pair['automatic'])

@app.get('/api/llm/job')
def llm_job():
    with lock:
        result=deepcopy(current_job)
        if result and result['status']=='running':
            result['elapsed_seconds']=max(result['elapsed_seconds'],round(time.monotonic()-job_started,1))
        return result

@app.get('/api/llm/status')
def llm_status():
    found,error,available=providers.catalog()
    names=list(found)
    ep=providers.endpoint()
    preferred=MODEL or 'qwen2.5:7b'
    if names and preferred not in names:preferred=names[0]
    return dict(models=names,api_host=ep[0].hostname if ep else None,available=available,error=error,preferred=preferred,job=llm_job())

def begin_analysis(x,example=False):
    global current_job,stop_event,job_started
    with lock:ensure_idle()
    models,_,_=providers.catalog()
    if x.judge and x.judge not in models: raise ValueError('Недоступная модель-судья.')
    if any(v.startswith('api:') for v in (x.model,x.judge or '')) and not x.consent:
        raise ValueError('Подтвердите передачу выбранного текста во внешний API.')
    if x.model not in models:
        raise ValueError('Выберите установленную локальную модель и обновите список.')
    with lock:
        ensure_idle()
        d,automatic=load()
        if x.project_id!=d['project']['id']:
            raise ValueError('Проект изменился. Обновите страницу.')
        if example:
            d=make_project(dict(DEFAULT,title='Проба LLM · Учебный пример на двух страницах'))
            automatic=deepcopy(d)
            name='implicit_ru.pdf'
            add(d,automatic,(ROOT/'examples'/name).read_bytes(),name)
            doc=d['documents'][0]
            first,last=1,doc['pages']
        else:
            doc=require(get(d['documents'],x.document_id))
            first,last=x.first,x.last
        src=source(d,doc['id'])
        job=llm_jobs.new_run(d,doc,first,last,x.model,models[x.model])
        remote=any(v.startswith('api:') for v in (x.model,x.judge or ''))
        job.update(provider='api' if x.model.startswith('api:') else 'ollama',
                   strategy=x.strategy,judge=x.judge,judged=0,flagged=0,usage=[],
                   cost_known=not remote,cost_usd=None if remote else 0)
        if not example and x.excerpt is not None:
            selected=norm(x.excerpt)
            if first!=last or not 20<=len(selected)<=llm_jobs.MAX_CHARS:
                raise ValueError('Выберите фрагмент одной страницы длиной 20–2400 символов.')
            if not quote_on(selected,page_data(d,doc['id'],first)):
                raise ValueError('Фрагмент не найден на указанной странице. Скопируйте текст из PDF.')
            job['excerpt']=selected
        stop_event=threading.Event()
        if example:persist(d,automatic)
        current_job=deepcopy(job)
        job_started=time.monotonic()
        task=threading.Thread(target=_worker,
            args=(d,automatic,src,job,DATA/'audit',stop_event),daemon=True)
        task.start()
        return deepcopy(current_job)

@app.post('/api/llm/demo')
def llm_demo(x:Selection):
    return begin_analysis(x,True)

@app.post('/api/llm/start')
def llm_start(x:PageRange):
    return begin_analysis(x)

@app.post('/api/llm/cancel')
def llm_cancel(x:dict):
    with lock:
        if not current_job or x.get('id')!=current_job['id']:
            raise ValueError('Выбранный прогон не найден.')
        if current_job['status']=='running':
            stop_event.set()
        return deepcopy(current_job)

@app.post('/api/upload')
def upload(files:list[UploadFile]):
    with lock:
        ensure_idle()
        d,auto=load()
        for f in files:
            name=Path((f.filename or 'file.pdf').replace('\\','/')).name
            b=f.file.read(64*1024*1024+1)
            if len(b)>64*1024*1024:raise ValueError('Превышен предел 64 МиБ на файл. Предыдущие документы сохранены')
            add(d,auto,b,name)
            persist(d,auto)
        return state()
@app.post('/api/{action}')
def change(action:str,x:dict):
    with lock:
        ensure_idle()
        d,auto=load()
        if action=='project':
            d=make_project(ProjectInput.model_validate(x).model_dump())
            auto=deepcopy(d)
        elif action=='settings':
            prev=deepcopy(d['project'])
            d['project'].update(ProjectInput.model_validate(x).model_dump())
            for r in d['recommendations']:
                if prev['age']!=d['project']['age'] and r['status']=='approved':
                    r['status']='pending'
                    for q in d['quality_criteria']:
                        if q['recommendation_id']==r['id']:q['status']='pending'
                revise(d,r)
            history(d,'settings',prev['id'],prev,d['project'])
        elif action=='recording':
            open_recording(x['name'])
            return state()
        elif action=='demo':
            demo()
            return state()
        elif action=='open':
            if not bundle_path(x['id']).exists():raise ValueError('Проект не найден')
            write(DATA/'current',x['id'].encode())
            return state()
        elif action=='sample':
            name=x['filename']
            if name not in AVAILABLE:raise ValueError('Нет такого примера')
            add(d,auto,(CORPUS/name).read_bytes(),name)
        elif action=='reprocess':
            doc=require(get(d['documents'],x['id']))
            add(d,auto,source(d,x['id']).read_bytes(),doc['filename'])
        elif action=='edit':
            x['cards']=[Fields.model_validate(fields).model_dump(exclude_unset=True) for fields in x.get('cards',[])]
            edit(d,x)
        elif action=='merge':merge(d,x['ids'])
        elif action=='manual':
            r=dict(id=uid('rec'),evidence_ids=[],statement=x['statement'].strip(),comment=x.get('comment') or None,
                   section=x['section'],udd=None,uur=None,status='pending',provenance='manual',origin='expert',issues=[])
            d['recommendations'].append(r)
            history(d,'manual',r['id'],{},r)
        elif action=='from_quote':
            doc=require(get(d['documents'],x['document_id']))
            n=int(x['page'])
            raw=page_data(d,doc['id'],n)
            q=norm(x['quote'])
            if not quote_on(q,raw): raise ValueError('Цитата не найдена. Скопируйте фрагмент из текста этой страницы')
            c=card(q,x['text'],None,None,kind=x['kind'],section=x['section'],direction=x['direction'],rule='Ручная карточка')
            r=add_card(d,doc,n,c,raw,manual=True)
            if not r:raise ValueError('Эта карточка уже существует')
            history(d,'from_quote',r['id'],{},r)
            update_conflicts(d)
        else:raise ValueError('Неизвестное действие')
        persist(d,auto)
        return state()

if __name__=='__main__':
    arg=argparse.ArgumentParser()
    arg.add_argument('--port',type=int,default=8765)
    arg.add_argument('--ollama',default=None,help='Предпочитаемая локальная модель для окна анализа')
    arg.add_argument('--no-browser',action='store_true')
    args=arg.parse_args()
    MODEL=args.ollama
    load()
    url=f'http://127.0.0.1:{args.port}/'
    print(url,flush=True)
    if not args.no_browser: threading.Timer(1,webbrowser.open,args=[url]).start()
    uvicorn.run(app,host='127.0.0.1',port=args.port,log_level='warning')
