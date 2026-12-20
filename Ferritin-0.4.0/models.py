"""The persisted representation and the versioned export deliberately coincide."""
from pathlib import Path
from knowledge import Triple
import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parent
CODES = json.loads((ROOT/'corpus/codes.json').read_text('utf-8'))
SECTIONS = dict(zip("1234567", ["Краткая информация", "Диагностика", "Лечение",
                              "Реабилитация", "Профилактика", "Организация оказания медицинской помощи",
                              "Дополнительная информация"]))
Section = Literal["1","2","3","4","5","6","7"]
Status = Literal["pending","approved","rejected"]
Kind = Literal["recommendation","result"]
Direction = Literal["positive","negative","conditional","descriptive"]
Age = Literal["Взрослые","Дети","Взрослые и дети"]
Code = Literal['D50.0','D50.1','D50.8','D50.9']
Level = Literal['A','B','C']
class Entity(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
class ProjectInput(Entity):
    title: str = Field(min_length=2,max_length=240)
    age: Age
    icd_codes: list[Code] = Field(min_length=1)
    developer_org: str = Field(min_length=1,max_length=240)
class Project(ProjectInput):
    id: str
class Document(Entity):
    id: str
    filename: str
    sha256: str = Field(pattern='^[a-f0-9]{64}$')
    title: str|None
    authors: list[str]
    year: int|None
    journal: str|None
    doi: str|None
    pmid: str|None
    design: str|None
    url: str|None
    pages: int = Field(ge=0)
    processed_pages: list[int]
    skipped_pages: list[int]
    status: Literal['ok','empty','partial','error']
    errors: list[str]
class Fields(Entity):
    id: str
    text: str = Field(min_length=1,max_length=5000)
    kind: Kind
    population: str|None
    age: str|None
    action: str|None
    outcome: str|None
    conditions: str|None
    dosage: str|None
    timing: str|None
    thresholds: str|None
    limitations: str|None
    direction: Direction
    knowledge: Triple|None=None

class Review(Entity):
    verdict: Literal['supported','partial','contradiction','insufficient','error']
    reason: str = Field(min_length=1,max_length=800)
    model: str
    fingerprint: str

class Span(Entity):
    page: int = Field(ge=1)
    quote: str = Field(min_length=1)

class Card(Fields):
    review: Review|None=None
    routing: str|None=None
    source_spans: list[Span] = Field(default_factory=list)
    document_id: str
    page: int = Field(ge=1)
    quote: str = Field(min_length=1)
    status: Status
    issues: list[str]
    quote_found: bool
    section: Section
    rule: str
class Recommendation(Entity):
    provenance: Literal['auto','auto+expert_review','manual']|None=None
    id: str
    evidence_ids: list[str]
    section: Section
    statement: str = Field(min_length=1,max_length=5000)
    comment: str|None
    udd: int|None = Field(ge=1,le=5,strict=True)
    uur: Level|None
    status: Status
    origin: Literal['source','proposal','expert']
    issues:list[str]
class Criterion(Entity):
    id:str
    recommendation_id:str
    text:str
    status:Status
class Conflict(Entity):
    id:str
    evidence_ids:list[str]
    reason:str
class Edit(Entity):
    at:str
    action:str
    target_id:str
    before:dict
    after:dict
class Report(Entity):
    elapsed_seconds:float
    requests:int
    input_tokens:int
    output_tokens:int
    cost_usd:float|None
    engine:str
    processed_pages:int
    total_pages:int
    errors:list[str]
    updated_at:str
class Run(Entity):
    provider: Literal['ollama','api']='ollama'
    strategy: Literal['joint','separate']='joint'
    judge: str|None=None
    judged: int=0
    flagged: int=0
    usage: list[dict]=Field(default_factory=list)
    cost_known: bool=True
    cost_usd: float|None=0
    id: str
    project_id: str
    document_id: str
    model: str
    excerpt: str | None = None
    model_digest: str
    prompt_sha256: str
    first: int = Field(ge=1)
    last: int = Field(ge=1)
    started_at: str
    status: Literal["running","completed","partial","failed","cancelled"]
    total: int
    done: int
    requests: int
    added: int
    duplicates: int
    rejected: int
    input_tokens: int
    output_tokens: int
    elapsed_seconds: float
    errors: list[str]
    skipped_pages: list[int]
    failed_chunks: list[int]
    options: dict[str,int]
    max_chars: int
    overlap: int
    card_ids: list[str]

class Export(Entity):
    llm_runs: list[Run] = Field(default_factory=list)
    schema_version: Literal['1.0.0','1.1.0','1.2.0']
    project:Project
    documents:list[Document]
    evidence_cards:list[Card]
    recommendations:list[Recommendation]
    quality_criteria:list[Criterion]
    conflicts:list[Conflict]
    expert_edits:list[Edit]
    processing_report:Report

def validate(data):
    """Schema plus cross-object invariants before any commit or export."""
    Export.model_validate(data)
    def entities(k):
        arr=data[k]
        items={v['id']:v for v in arr}
        if len(arr)!=len(items): raise ValueError('Повтор идентификатора в '+k)
        return items
    docs=entities('documents')
    cards=entities('evidence_cards')
    recs=entities('recommendations')
    criteria=entities('quality_criteria')
    conflicts=entities('conflicts')
    for d in docs.values():
        if sorted(d['processed_pages']+d['skipped_pages'])!=list(range(1,d['pages']+1)):
            raise ValueError('Нарушено покрытие страниц')
    for c in cards.values():
        if c['document_id'] not in docs or c['page'] not in docs[c['document_id']]['processed_pages']:
            raise ValueError('Отсутствует исходная страница')
        spans=c.get('source_spans',[])
        if spans:
            numbers=[s['page'] for s in spans]
            if numbers!=list(range(c['page'],c['page']+len(spans))) or not set(numbers).issubset(docs[c['document_id']]['processed_pages']):
                raise ValueError('Цитата пересекает пропуск или ссылается на чужую страницу')
            if ' '.join(s['quote'] for s in spans)!=c['quote']:
                raise ValueError('Фрагменты расходятся с полной цитатой')
        if c['status']=='approved' and (not c['quote_found'] or c['issues']):
            raise ValueError('У подтверждённой карточки есть замечания')
    for run in data.get('llm_runs',[]):
        doc=docs.get(run['document_id'])
        if not doc or data['project']['id']!=run['project_id'] or not 1<=run['first']<=run['last']<=doc['pages']:
            raise ValueError('Неверный документ или диапазон анализа')
        if not 0<=run['done']<=run['total'] or not set(run['card_ids'])<=cards.keys():
            raise ValueError('Неверное состояние анализа')
    links=[]
    for r in recs.values():
        ids=r['evidence_ids']
        if bool(ids)==(r['origin']=='expert'): raise ValueError('Недопустимое происхождение тезиса')
        if any(x not in cards or cards[x]['status']!=r['status'] or cards[x]['section']!=r['section'] for x in ids):
            raise ValueError('Нарушена связь тезиса с карточкой')
        if r['status']=='approved' and r['issues']: raise ValueError('Остались замечания к тезису')
        links.extend(ids)
    if sorted(links)!=sorted(cards): raise ValueError('Карточка без связи или с двойной связью')
    for q in criteria.values():
        if q['recommendation_id'] not in recs: raise ValueError('Нет тезиса для критерия')
        if q['status']=='approved' and recs[q['recommendation_id']]['status']!='approved':
            raise ValueError('Сначала подтвердите связанный тезис')
    for pair in conflicts.values():
        if not set(pair['evidence_ids'])<=cards.keys(): raise ValueError('Нет участника противоречия')
    return data

if __name__=='__main__':
    schema={'$schema':'https://json-schema.org/draft/2020-12/schema','$id':'urn:ferritin:export:1.2.0',**Export.model_json_schema()}
    (ROOT/'schema.json').write_text(json.dumps(schema,ensure_ascii=False,indent=2),'utf-8')
