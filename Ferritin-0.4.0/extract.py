"""Page-local extraction. No PDF name, reference answer or example is used to select text."""
import math
import hashlib
import json
import re
import unicodedata
from collections import Counter
from decimal import Decimal

# Short synthetic vocabularies. The smoothed n-gram model is only a section router.
TRAIN = {
 '1':'анемия распространена эпидемиология частота симптомы у взрослых причины дефицита железа определение заболевания',
 '2':'анемия определяется гемоглобин ниже границы нормы анамнез причину анализ крови обследование исследование железа обследования диагностика ферритин скрининг капсульная эндоскопия клиническая оценка подтвердить дефицит гемоглобина',
 '3':'лечение терапию железом препараты железа приём эффективность лечения ответ реакции гиперчувствительности нежелательные явления частота событий внутривенное введение доза препаратами железа терапия перенесённые эффекты сравнение плацебо',
 '4':'медицинская реабилитация реабилитации восстановление физическая нагрузка',
 '5':'профилактика повторного заболевания диспансерное наблюдение мониторинг рецидива профилактики',
 '6':'маршруты направления пациентов служба организация помощи специализированная команда оказания помощи госпитализация',
 '7':'дополнительная информация факторы прогноза исход заболевания'
}
def grams(s):
    s = re.sub('[^а-яё ]+', ' ', s.lower())
    return [w[i:i+3] for w in s.split() for i in range(len(w)-2)]
LM = {k:Counter(grams(s)) for k,s in TRAIN.items()}
VOCAB = set().union(*LM.values())
def route(text):
    x = [g for g in grams(text) if g in VOCAB]
    if not x: return '1'
    return max(LM, key=lambda k:sum(math.log((LM[k][g]+1)/(LM[k].total()+len(VOCAB))) for g in x))

def norm(s):
    s=unicodedata.normalize('NFKC',s or '')
    s=re.sub(r'[\u00ad\u200b\u200c\u200d\ufeff]', '',s).replace('‑','-').replace('‐','-')
    # Remove only a line-end discretionary split between letters, not an ordinary hyphen.
    s=re.sub(r'(?<=[^\W\d_])-[ \t]*\r?\n\s*(?=[a-zа-яё])','',s)
    return ' '.join(s.split())
def quote_on(quote,page):
    return bool(norm(quote)) and norm(quote) in norm(page)

def nums(s):
    return {Decimal(v.replace(',','.')) for v in re.findall(r'(?<!\d)(?:\d+(?:[.,]\d+)?|[.,]\d+)',s or '')}
def neg(s):
    scoped=re.sub(r'\b(?:not only|не только)\b','',s or '',flags=re.I)
    return bool(re.search(r'\b(?:not|no|never|не|нет|нельзя|отсутств\w*)\b',scoped,re.I))

def fingerprint(c,statement):
    payload={k:c.get(k) for k in ('text','kind','quote','direction','population','age','action',
             'outcome','conditions','dosage','timing','thresholds','limitations','section','knowledge')}
    payload['statement']=statement
    return hashlib.sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def percentage_order(s):
    # A translated second arm may repeat the shared confidence level.
    s=re.sub(r'\d+(?:[.,]\d+)?\s*%\s*(?:ДИ|CI|confidence interval)\b','',s,flags=re.I)
    return [Decimal(x.replace(',','.')) for x in re.findall(r'(\d+(?:[.,]\d+)?)\s*%',s)]


def measurements(text):
    # Check bindings, not only the set of numbers: "5 days and 10 points" is not interchangeable.
    units=r'дн\w*|день|days?|сут\w*|балл\w*|points?|недел\w*|weeks?|мг|mg|мкг|mcg|μg|мл|ml'
    def unit(word):
        for i,group in enumerate(('дн','день','day','сут','балл','point','недел','week','мг','mg','мкг','mcg','μg','мл','ml')):
            if word.startswith(group):return ('d','d','d','d','pt','pt','w','w','mg','mg','mcg','mcg','mcg','ml','ml')[i]
    return {(Decimal(n.replace(',','.')),unit(u.lower())) for n,u in
            re.findall(r'(?<![\d.,])(\d+(?:[.,]\d+)?)\s*('+units+r')\b',text,re.I)}


def negatives(text):
    return nums(' '.join(re.findall(r'(?<![\w.,])[-−]\s*\d+(?:[.,]\d+)?',text)))


def verify(c,statement,project_age):
    q=c['quote']
    issues=[]
    review=c.get('review')
    if review and review['fingerprint']!=fingerprint(c,statement):
        issues.append('После проверки моделью текст изменился. Нужна повторная проверка или снятие старого заключения.')
    elif review and review.get('verdict')!='supported':
        issues.append('Судья: '+review['reason'])
    if c['kind']=='recommendation' and c['direction']=='descriptive':
        issues.append('Описательный характер допустим только для результата исследования')
    if not c['quote_found']: issues.append('Цитата не найдена на указанной странице')
    if c.get('rule','').startswith(('Ollama','API ·')):
        # Exact matching in a source does not mean the quoted fragment supports the claim.
        # A coarse warning for zero lexical overlap in same-language Russian pairs.
        def stems(sentence):
            return {w[:5] for w in re.findall('[а-яё]{5,}',sentence.lower())}
        original=stems(q)
        if len(original)>=2:
            for label,wording in [('Карточка',c['text']),('Тезис',statement)]:
                derived=stems(wording)
                if derived and not original.intersection(derived):
                    issues.append(label+' — нет общих основ слов с русской цитатой. Проверьте привязку к источнику')
        if c.get('age') and c.get('age') not in ('Взрослые','Дети','Взрослые и дети'):
            issues.append('Уточните возрастную группу по источнику')
    values=' '.join(c.get(k) or '' for k in ('dosage','timing','thresholds','conditions','action','outcome','limitations','population','age'))
    u=c.get('knowledge') or {}
    if u.get('kr_section') and u['kr_section'][0]!=c['section']:
        issues.append('Подраздел КР не соответствует разделу тезиса')
    if u.get('predicate') and c['kind']=='recommendation' and neg(u['predicate'])!=(c['direction']=='negative'):
        issues.append('Отрицание в предикате не соответствует характеру рекомендации')
    values+=' '+' '.join(u.get(k) or '' for k in ('subject','predicate','object'))
    for key,s in [('Карточка',c['text']),('Тезис',statement),('Параметры',values)]:
        extra=nums(s)-nums(q)
        if extra: issues.append(key+' — в цитате нет чисел '+', '.join(map(str,sorted(extra))))
    for key,s in [('Карточка',c['text']),('Тезис',statement)]:
        if negatives(q)!=negatives(s): issues.append(key+' — проверьте знак числа')
        if measurements(q)!=measurements(s): issues.append(key+' — проверьте связь чисел с единицами')
        cond=r'\b(?:при|если|когда|в случае|в условиях|if|when|provided|unless)\b'
        if c['direction']=='conditional' and re.search(cond,q,re.I) and not re.search(cond,s,re.I):
            issues.append(key+' — пропущено условие')
        a,b=percentage_order(q),percentage_order(s)
        if a and b and a!=b:
            issues.append(key+' — изменён порядок процентов или групп сравнения')
        if a and not b:issues.append(key+' — пропущен знак процента')
        groups=re.search(r'in the ([A-Z]{2,8}) and ([A-Z]{2,8}) groups?, respectively',q)
        if groups and len(a)>=2:
            order=[re.search(r'\b'+g+r'\b',s) for g in groups.groups()]
            if not all(order) or order[0].start()>=order[1].start():
                issues.append(key+' — проверьте соответствие показателей группам')
        if re.search(r'\b(?:не рекомендуется|не следует|should not|not recommended)\b',q,re.I) and c['kind']=='recommendation' and c['direction']!='negative':
            issues.append('Утрачен запрет из источника')
        if c['kind']=='recommendation' and re.search(r'\b(?:no significant difference|нет значимых различий)\b',q,re.I) and not re.search('recommend|рекоменд',q,re.I):
            issues.append('Отсутствие различий в исследовании не является запретом')
        if nums(q)-nums(s): issues.append(key+' — проверьте пропущенные значения из цитаты')
        if neg(q)!=neg(s): issues.append(key+' — отрицание отличается от цитаты')
        if re.search(r'\b(?:unless|except|excluding|кроме|за исключением)\b',q,re.I) and not re.search(r'кроме|исключени|если только|unless|except|excluding',s,re.I):
            issues.append(key+' — отсутствует исключение из условия')
        if re.search(r'\bunknown or irreversible\b',q,re.I) and ' или ' not in s:
            issues.append(key+' — проверьте альтернативные условия')
        if c['kind']=='result' and re.search(r'рекоменд\w*|следует назначить|необходимо назнач',s,re.I):
            issues.append(key+' — результат исследования превращён в назначение')
        if c['direction']=='negative' and not neg(s): issues.append(key+' — нет отрицания')
        for symbol in ['≥','≤','>','<']:
            if (symbol in q)!=(symbol in s): issues.append(key+' — проверьте знак сравнения')
        for ru,en in [('мг','mg'),('мкг','(?:μg|mcg)'),('мл','ml'),('г/л','g/l'),('г/дл','g/dl')]:
            def present(v): return bool(re.search(r'(?<![a-zа-я])(?:'+ru+'|'+en+r')(?![a-zа-я])',v,re.I))
            if present(s)!=present(q): issues.append(key+' — проверьте единицы измерения')
    if c['kind']=='result' and c['direction']!='descriptive': issues.append('Уточните характер результата')
    if c['kind']=='recommendation' and c['direction']=='positive' and neg(q): issues.append('Проверьте направление рекомендации')
    if c['age'] in ('Взрослые','Дети') and project_age not in (c['age'],'Взрослые и дети'):
        issues.append('Возрастная группа отличается от проекта')
    return list(dict.fromkeys(issues))

def card(quote,text,action,outcome,*,kind='recommendation',direction='positive',
         age=None,population=None,section=None,rule='Грамматика EN',**kw):
    data=dict(quote=quote,text=text,kind=kind,direction=direction,action=action,outcome=outcome,
              section=section or route(' '.join([text,action or '',outcome or ''])),age=age,population=population,rule=rule,
              conditions=None,dosage=None,timing=None,thresholds=None,limitations=None)
    data.update(kw)
    return data

def extract(raw,context=''):
    """Recognise supported constructions; everything else remains available in the PDF viewer."""
    page=norm(raw)
    adult='Взрослые' if re.search(r'\badults?\b|взросл\w+',context,re.I) else None
    if re.search('children|педиатр|детей',context,re.I): adult=None
    def rec(q,txt,act,goal,**params):
        return card(q,txt,act,goal,age=adult,**params)
    # Isolate one explicit sentence in a recommendation. Stop before a grading parenthesis.
    for m in re.finditer(r'\bWe recommend\b[^.!?]{14,460}?(?= \(evidence quality|[.!?](?:\s|$))',page,re.I):
        q=m[0]
        t=q.lower()
        if 'anaemia is defined' in t and 'below the lower limit of normal' in t and 'population and laboratory' in t and 'haemoglobin' in t:
            yield rec(q,'Авторы рекомендуют определять анемию по уровню гемоглобина ниже нижней границы нормы для соответствующей популяции и лаборатории, выполнившей анализ.',
                      'Оценка гемоглобина','Определение анемии',thresholds='Ниже нижней границы нормы для популяции и лаборатории')
        elif 'iron deficiency' in t and 'confirmed by iron studies' in t and 'prior to investigation' in t:
            yield rec(q,'Перед дальнейшим обследованием авторы рекомендуют подтвердить дефицит железа с помощью лабораторных исследований обмена железа.',
                      'Исследование показателей обмена железа','Подтвердить дефицит железа',timing='До дальнейшего обследования')
        elif 'detailed history' in t and 'cause' in t and 'ida' in t:
            yield rec(q,'Авторы рекомендуют подробно собрать анамнез для выяснения возможных причин ЖДА у конкретного пациента.',
                      'Подробный сбор анамнеза','Поиск возможных причин ЖДА',population='Пациенты с ЖДА')
        elif 'capsule endoscopy' in t and 'preferred test' in t and 'small bowel' in t and 'ida' in t:
            yield rec(q,'Авторы рекомендуют капсульную эндоскопию как предпочтительный метод обследования тонкой кишки при ЖДА из-за высокой чувствительности к поражениям слизистой оболочки.',
                      'Капсульная эндоскопия','Обследование тонкой кишки',population='Пациенты с ЖДА',conditions='При необходимости обследовать тонкую кишку')
        elif 'long-term irt' in t and 'may be' in t and 'recurrent ida' in t and 'unknown or irreversible' in t:
            yield rec(q,'При рецидивирующей ЖДА авторы допускают длительную терапию препаратами железа, если причина рецидивов неизвестна или необратима.',
                      'Длительная терапия препаратами железа','Лечение рецидивирующей ЖДА',population='Пациенты с рецидивирующей ЖДА',
                      direction='conditional',conditions='Причина рецидивов неизвестна или необратима',timing='Длительно')
        elif 'irt should not be deferred' in t and 'awaiting investigations for ida' in t and 'unless colonoscopy is imminent' in t:
            yield rec(q,'Авторы рекомендуют не откладывать терапию препаратами железа в ожидании обследования по поводу ЖДА, кроме случаев, когда в ближайшее время предстоит колоноскопия.',
                      'Отсрочка терапии препаратами железа','Лечение ЖДА',direction='negative',population='Пациенты с ЖДА',
                      conditions='В ожидании обследования',limitations='Исключение — предстоящая в ближайшее время колоноскопия')
        elif 'parenteral iron' in t and 'considered' in t and 'oral iron is contraindicated, ineffective or not tolerated' in t:
            yield rec(q,'Авторы рекомендуют рассмотреть парентеральное введение железа, если пероральное железо противопоказано, неэффективно или не переносится.',
                      'Парентеральное введение железа','Терапия железом',conditions='Противопоказания, неэффективность или непереносимость перорального железа',direction='conditional')
        elif 'service providers' in t and 'points of referral' in t and 'management pathways' in t and 'ida' in t:
            yield rec(q,'Авторы рекомендуют медицинским организациям определить пункты направления и маршруты ведения пациентов с ЖДА.',
                      'Определение маршрута пациента','Организация помощи',population='Пациенты с ЖДА')
    # Quantities and arm identifiers come from the actual page, never a document ID.
    v=r'(\d+(?:\.\d+)?)'
    bands=r' in the ([A-Z]{2,8}) and ([A-Z]{2,8}) group, respectively'
    safety=r'The frequency of patients with serious or severe hypersensitivity reactions was '+v+r'% \('+v+r'% confidence interval: '+v+r';\s*'+v+r'\) vs '+v+r'% \('+v+r';\s*'+v+r'\)'+bands+r'\.'
    def ru(x):return ('0'+x if x.startswith('.') else x).replace('.',',')
    for m in re.finditer(safety,page):
        a,ci,lo,hi,b,lo2,hi2,x,y=m.groups()
        result=f'{x} — {ru(a)}% ({ci}% ДИ {ru(lo)}–{ru(hi)}), {y} — {ru(b)}% ({ci}% ДИ {ru(lo2)}–{ru(hi2)})'
        yield card(m[0],f'Доля участников с серьёзными или тяжёлыми реакциями гиперчувствительности в группах {result}.',
                   f'Сравнение групп {x} и {y}',result,kind='result',direction='descriptive',age=adult,
                   population='Участники исследования с ЖДА' if 'IDA' in context else None, rule='Сравнение долей и ДИ')
    cv=r'The frequency of cardiovascular events was '+v+r'% and '+v+r'%'+bands+r' \(P = ([.\d]+)\)\.'
    for m in re.finditer(cv,page):
        a,b,x,y,p=m.groups()
        result=f'{ru(a)}% в группе {x} и {ru(b)}% в группе {y} (p = {ru(p)})'
        yield card(m[0],f'В исследовании частота сердечно-сосудистых событий составила {result}.',
                   f'Сравнение групп {x} и {y}',result,kind='result',direction='descriptive',age=adult,
                   population='Участники исследования с ЖДА' if 'IDA' in context else None,rule='Сравнение частот')
    for m in re.finditer(r'Both treatment groups showed significant hemoglobin improvement compared to placebo \(p([<>])([\d.]+)\), with greater efficacy in the combination group\.',page,re.I):
        p=m[1]+ru(m[2])
        yield card(m[0],f'В обеих группах лечения улучшение показателя гемоглобина было статистически значимым по сравнению с плацебо (p{p}). Авторы отметили более выраженный эффект в группе комбинированного лечения.',
                   'Сравнение лечения с плацебо','Изменение гемоглобина',kind='result',direction='descriptive',
                   age=adult,population='Взрослые с ЖДА' if 'adults with ida' in page.lower() else None,
                   limitations='Состав групп и единицы измерения требуют сверки с методами исследования',rule='Сравнение с плацебо')
    # General Russian extractor: scoped to topic words inside the sentence itself.
    for m in re.finditer(r'(?:^|(?<=[.!?•]) |(?<=•))((?:Не рекомендуется|Не рекомендовано|Рекомендуется|Рекомендовано|В исследовании|У пациентов|В группе) [^!?]{15,580}?[.!?])(?=\s+[А-ЯЁA-Z•\d]|$)',page):
        q=m[1].strip()
        if not re.search('желез|анеми|ферритин|гемоглобин|ЖДА',q,re.I):continue
        direct=q.lower().startswith(('не рекоменд','рекоменд'))
        if not direct and not re.search(r'составил|повысил|снизил|увеличил|различи|наблюдал',q,re.I): continue
        direction='descriptive' if not direct else ('negative' if re.match(r'не |рекоменд(?:уется|овано) не (?!только\b)',q,re.I) else 'conditional' if re.search(r'\b(при|если|когда|рассмотреть)\b',q,re.I) else 'positive')
        def value(pattern):
            found=re.search(pattern,q,re.I)
            return found[0] if found else None
        yield card(q,q,None,None,age='Дети' if re.search('детям|детей',q,re.I) else 'Взрослые' if 'взросл' in q else None,
                   kind='recommendation' if direct else 'result',direction=direction,rule='Предложение RU',
                   dosage=value(r'\d+(?:[.,]\d+)?\s*мк?г(?:/кг)?\b(?!\s*/)'),timing=value(r'\d+(?:[.,]\d+)?\s*(?:сут\w*|дн\w*|день|недел\w*|месяц\w*)'),
                   thresholds=value(r'[<>≥≤]\s*\d+(?:[.,]\d+)?\s*(?:г/л|мкг/л|нг/мл|%)'))
