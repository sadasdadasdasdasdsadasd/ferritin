"""Lossless editorial model and narrow projections for the two KR contracts."""
from datetime import date
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

TYPES = {'2':'diagnostic','3':'therapeutic','4':'rehab','5':'preventive'}
SECTIONS = [f'{n}.{k}' for n, count in [(1,6),(2,5),(3,3)] for k in range(1,count+1)]+list('4567')
DESIGNS = ['meta_analysis_rct','systematic_review_rct','rct','meta_analysis_diagnostic',
           'diagnostic_with_reference','diagnostic_without_reference','cohort','case_control',
           'non_comparative','case_series','case_report','expert_opinion']
METHODS = ['surgery','diagnostics','drug','procedure','immobilization','rehabilitation','monitoring']


class Triple(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    subject: str|None = Field(None,min_length=1,max_length=1000)
    predicate: str|None = Field(None,min_length=1,max_length=300)
    object: str|None = Field(None,min_length=1,max_length=2000)
    intervention_type: Literal['diagnostic','therapeutic','rehab','preventive']|None=None
    kr_section: Literal[tuple(SECTIONS)]|None=None
    study_design: Literal[tuple(DESIGNS)]|None=None
    udd_source: int|None=Field(None,ge=1,le=5,strict=True)
    method_type: Literal[tuple(METHODS)]|None=None
    source_title: str|None=Field(None,min_length=3,max_length=500)


def infer(c,doc):
    """Draft only. No derived grades or unsupported clinical facts."""
    s=c['section']
    words=' '.join(c.get(k) or '' for k in ('action','outcome','text')).lower()
    sub=s if s in '4567' else None
    if s=='2':
        if 'анамнез' in words: sub='2.1'
        elif re.search('анализ крови|лаборатор|ферритин|гемоглобин', words): sub='2.3'
        elif 'эндоскоп' in words: sub='2.4'
    if s=='3' and re.search('препарат|терапи',words): sub='3.1'
    pred={'positive':'рекомендуется для','negative':'не рекомендуется для',
          'conditional':'рассматривается при условиях для','descriptive':'наблюдаемый результат'}
    return Triple(subject=c.get('action'),predicate=pred[c['direction']],object=c.get('outcome'),
                  kr_section=sub, intervention_type=TYPES.get(s), study_design='rct'
                  if re.search(r'\bрандомизированн',doc.get('design') or '',re.I) else None,
                  method_type={'2':'diagnostics','4':'rehabilitation'}.get(s),
                  source_title=(doc.get('title') or None) if len(doc.get('title') or '')>=3 else None
                  ).model_dump()


def provenance(d,r):
    if (r['origin']=='expert' or r.get('provenance')=='manual' or
        any(e['target_id']==r['id'] and e['action']=='from_quote' for e in d['expert_edits'])):
        return 'manual'
    return ('auto+expert_review' if r['status']=='approved' or
            any(e['target_id']==r['id'] for e in d['expert_edits']) else 'auto')


def migrate(d):
    docs={x['id']:x for x in d['documents']}
    for c in d['evidence_cards']:
        if not c.get('knowledge'):
            c['knowledge']=infer(c,docs[c['document_id']])
    for r in d['recommendations']:
        r['provenance']=provenance(d,r)
    d['schema_version']='1.2.0'


def project_kr(d):
    """Never use dummy UDD, DOI, age, polarity or clinical relationships for completeness."""
    p=d['project']
    docs={x['id']:x for x in d['documents']}
    cards={x['id']:x for x in d['evidence_cards']}
    disputed={cid for pair in d['conflicts'] for cid in pair['evidence_ids']}
    meta=dict(title=p['title'],year=date.today().year,icd_codes=p['icd_codes'],
              age_category={'Взрослые':'adults','Дети':'children','Взрослые и дети':'mixed'}[p['age']],
              developer_org=p['developer_org'],schema_version='1.0')
    evidence=[]; theses=[]; flat=[]; missing=[]
    criteria={q['recommendation_id']:q['text'] for q in d['quality_criteria']
              if q['status']=='approved' and q['text'].strip()}
    if len(meta['title'].strip())<5:
        raise ValueError('Для экспорта КР нужно название минимум из 5 символов.')
    for c in cards.values():
        u=c['knowledge']; doc=docs[c['document_id']]
        fields=['subject','predicate','object','source_title','study_design','udd_source']
        absent=[k for k in fields if not u.get(k)]
        if c['status']=='rejected' or not c['quote_found']: absent.append('нет допустимой цитаты')
        if absent:
            missing.append({'id':c['id'],'fields':absent,'format':'kr'})
            continue
        src={k:doc[k] for k in ('authors','year','doi','pmid','journal') if doc.get(k)}
        if not 1900<=src.get('year',2000)<=2100: src.pop('year',None)
        if not re.fullmatch('[0-9]+',src.get('pmid','')): src.pop('pmid',None)
        src.update(title=u['source_title'],study_design=u['study_design'])
        evidence.append(dict(id=c['id'],**{k:u[k] for k in ('subject','predicate','object','intervention_type','udd_source','kr_section') if u.get(k)},
                         source=src,negation=c['direction']=='negative',direction=c['direction'],
                         verification_status='conflicted' if c['id'] in disputed else
                         'verified' if c['status']=='approved' and not c['issues'] else 'unverified',
                         verification_notes='; '.join(c['issues']), document_id=c['document_id'],
                         source_spans=c.get('source_spans') or [dict(page=c['page'],quote=c['quote'])]))
    known={e['id'] for e in evidence}
    for r in d['recommendations']:
        ids=r['evidence_ids']
        group=[cards[i] for i in ids]
        absent=[]
        if not group or r['origin']!='source' or any(c['kind']!='recommendation' for c in group):
            absent.append('нет прямой рекомендации источника')
        if any(c['direction']=='descriptive' for c in group): absent.append('описательный характер')
        if r['status']!='approved' or set(ids)&disputed: absent.append('требуется проверка')
        if len(r['statement'].strip())<10: absent.append('короткий тезис')
        if group:
            c=group[0]; u=c['knowledge']; sub=u.get('kr_section')
            if not sub or sub[0]!=r['section']:absent.append('kr_section')
            if any(x['knowledge'].get('kr_section')!=sub or x['direction']!=c['direction'] for x in group):
                absent.append('неоднородная группа')
        if absent:
            missing.append(dict(id=r['id'],fields=absent,format='kr + flat'))
            continue
        flat_needs=[k for k in ('action','population','outcome') if not c.get(k)]
        if not u.get('method_type'): flat_needs.append('method_type')
        if sub not in SECTIONS[4:]:flat_needs.append('kr_section')
        if flat_needs:
            missing.append(dict(id=r['id'],fields=flat_needs,format='flat'))
        else:
            flat.append(dict(method=c['action'],method_type=u['method_type'],diagnosis=p['title'],
                             patient_group=c['population'],goal=c['outcome'],statement=r['statement'],
                             recommendation_type={'positive':'recommended','negative':'not_recommended',
                                                  'conditional':'conditional'}[c['direction']],
                             kr_section=sub,evidence_grade=r['udd'],
                             is_quality_criterion=r['id'] in criteria,
                             criterion_text=criteria.get(r['id']),
                             evidence_level={'A':'А','B':'В','C':'С',None:None}[r['uur']],
                             conditions=[c['conditions']] if c.get('conditions') else [],
                             timing=c.get('timing'),dosage=c.get('dosage'),
                             **({'source_quote':c['quote']} if len(c['quote'])<=240 else {})))
        required=[k for k in ('udd','uur') if not r.get(k)]
        if len((r.get('comment') or '').strip())<5:required.append('grade_rationale')
        if not set(ids)<=known: required.append('evidence_refs')
        if not u.get('intervention_type') or any(x['knowledge'].get('intervention_type')!=u['intervention_type'] for x in group):
            required.append('intervention_type')
        if required:
            missing.append(dict(id=r['id'],fields=required,format='kr'))
            continue
        intervention=dict(type=u['intervention_type'],
                          scale_ref='udd_diagnostic' if u['intervention_type']=='diagnostic' else 'udd_treatment')
        for k,name in [('action','action'),('population','target_population'),('outcome','outcome')]:
            if c.get(k):intervention[name]=c[k]
        theses.append(dict(id=r['id'],kr_section=sub,statement=r['statement'],
                           direction='negative' if c['direction']=='negative' else 'positive',
                           intervention=intervention,evidence_refs=ids,udd=r['udd'],uur=r['uur'],
                           grade_rationale=r['comment'],provenance=provenance(d,r),
                           review_flags=['conditional'] if c['direction']=='conditional' else []))
    return {'kr':dict(kr_meta=meta,evidence_units=evidence,recommendation_theses=theses),
            'flat':flat,'gaps':missing}
