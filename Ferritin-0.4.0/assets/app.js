(() => {
'use strict';
const $ = (s,base=document)=>base.querySelector(s);
const $$ = (s,base=document)=>[...base.querySelectorAll(s)];
const h = (s='')=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const enc = encodeURIComponent;
const paths={
  chip:'M5 5h14v14H5z M9 9h6v6H9z M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3',
  stop:'M5 5h14v14H5z',
  book:'M3 4h7l2 2 2-2h7v15h-7l-2 2-2-2H3z M12 6v15',
  papers:'M5 6h10v15H3V6z M8 3h10l3 3v11h-3 M6 11h6 M6 15h5',
  network:'M12 7v5M5 17v-5h14v5M9 2h6v5H9zM2 17h6v5H2zM16 17h6v5h-6z',
  bars:'M3 3v18h18 M8 16v-5 M13 16V5 M18 16V8',
  down:'M6 9l6 6 6-6',left:'M15 5l-7 7 7 7',right:'M9 5l7 7-7 7',close:'M5 5l14 14M5 19L19 5',
  upload:'M12 16V3m-6 6 6-6 6 6M4 15v5h16v-5',download:'M12 3v13m-5-5 5 5 5-5M4 16v5h16v-5',
  plus:'M5 12h14 M12 5v14',edit:'M16 4l4 4M4 16L17 3q1-1 2 0l2 2q1 1 0 2L8 20l-5 1z',
  search:'M18 10a7.5 7.5 0 1 0-15 0 7.5 7.5 0 1 0 15 0M16 16l5 5',
  merge:'M4 20v-3q0-3 4-5l4-2V3m8 17v-3q0-3-3-5l-5-2M7 8l5-5 5 5',
  save:'M4 3h13l4 4v14H3V3z M8 3v6h8V3M7 21v-8h10v8',
  check:'M4 12l5 5L20 6',circle:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M7 12l3 3 7-7',
  ext:'M13 4h7v7M20 4l-10 10M9 5H4v15h15v-5',
  quote:'M3 12l5-8h4l-4 8h2v7H3z M14 12l5-8h3l-4 8h3v7h-7z',
  clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 6v6l4 3',
  file:'M6 2h8l5 5v15H5V2h1M14 2v6h5 M9 12h6M9 16h5',
  redo:'M4 4v6h6 M4 10a8 8 0 1 1 1 7',
};
const ico=n=>`<svg class="appIcon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[n]}"/></svg>`;
const btn=(a,label,icon='',cls='',v='')=>`<button type="button" class="appBtn ${cls}" data-act="${a}" data-v="${h(v)}">${icon?ico(icon):''}${h(label)}</button>`;
const ib=(a,label,icon,v='')=>`<button type="button" class="iconBtn" aria-label="${h(label)}" title="${h(label)}" data-act="${a}" data-v="${h(v)}">${ico(icon)}</button>`;
const link=(url,label,icon='ext',cls='linkBtn')=>`<a href="${h(url)}" class="${cls}" target="_blank" rel="noopener noreferrer">${h(label)} ${ico(icon)}</a>`;
const option=(v,t,c)=>`<option value="${h(v)}" ${String(c)===String(v)?'selected':''}>${h(t)}</option>`;
const sel=(name,label,variants,val)=>`<label>${h(label)}<select name="${name}">${Object.entries(variants).map(([v,t])=>option(v,t,val)).join('')}</select></label>`;
const ta=(name,label,v,rows=2,extra='')=>`<label>${h(label)}<textarea rows="${rows}" name="${name}" ${extra}>${h(v)}</textarea></label>`;
const inp=(name,label,v)=>`<label>${h(label)}<input name="${name}" value="${h(v)}" required></label>`;
const warning=messages=>messages.filter(Boolean).length?`<div class="warn">${[...new Set(messages.filter(Boolean))].map(s=>`<p>${h(s)}</p>`).join('')}</div>`:'';
const statuses={pending:'На проверке',approved:'Подтверждён',rejected:'Отклонён'};
const docStatuses={ok:'Обработан',empty:'Без результатов',partial:'Частично',error:'Ошибка'};
const kinds={recommendation:'Рекомендация источника',result:'Результат исследования'};
const directions={positive:'Положительный',negative:'Отрицательный',conditional:'Условный',descriptive:'Описательный'};
const origins={source:'Из источника',proposal:'Предложение для проверки',expert:'Экспертное дополнение'};
const tag=v=>`<span class="tag ${h(v)}">${h(statuses[v]||docStatuses[v]||v)}</span>`;
const tabs={edit:['Тезисы','book'],docs:['Источники','papers'],graph:['Граф','network'],report:['Отчёт','bars']};
const fields={population:'Группа пациентов',age:'Возраст',action:'Действие или метод',outcome:'Цель или исход',conditions:'Условия',limitations:'Ограничения',dosage:'Доза',timing:'Сроки',thresholds:'Пороговые значения'};
const modal=$('#modal');
let S,tab='edit',current=null,dirty=false,busy=false,timer,search='',filter='',section='',merging=false,picks=new Set(),docFilter='',sourceIndex=0,spanIndex=0;
const fromLLM=c=>/^(Ollama|API ·)/i.test(c?.rule||'');
function knowledgeFields(c,levels){
  const k=c.knowledge||{},opts=items=>Object.fromEntries([['','Не задано'],...items.map(v=>[v,v])]);
  const types={'':'Не задан','diagnostic':'Диагностика','therapeutic':'Лечение','preventive':'Профилактика',rehab:'Реабилитация'};
  return `<details class="fold"><summary>Онтология · расширенный триплет</summary><div class="stack">
    <p class="appNote mini">Черновая разметка. Уточните по источнику, не заполняйте неизвестное.</p>
    ${[['subject','Субъект'],['predicate','Отношение'],['object','Объект'],['source_title','Название публикации']].map(([n,t])=>ta('kr_'+n,t,k[n],2)).join('')}
    ${sel('kr_intervention_type','Тип вмешательства',types,k.intervention_type||'')}
    ${sel('kr_kr_section','Подраздел КР',opts(S.ontology.sections),k.kr_section||'')}
    ${sel('kr_method_type','Метод для плоской схемы',opts(S.ontology.methods),k.method_type||'')}
    ${sel('kr_study_design','Дизайн исследования',opts(S.ontology.designs),k.study_design||'')}
    ${sel('kr_udd_source','УДД источника',levels,k.udd_source??'')}
  </div></details>`;
}
const llmLabel='<span class="llmLabel">LLM</span>';
const spans=c=>c.source_spans?.length?c.source_spans:[{page:c.page,quote:c.quote}];
const byId=(list,id)=>list.find(x=>x.id===id);
const cards=r=>r.evidence_ids.map(id=>byId(S.evidence_cards,id)).filter(Boolean);
const fileFor=c=>byId(S.documents,c?.document_id);
const related=(r,c)=>r.evidence_ids.some(id=>c.evidence_ids.includes(id));
const editor=()=>byId(S.recommendations,current);
const pageURL=(d,p)=>`/api/page/${enc(d.id)}/${p}`;
const pdfURL=(d,p=1)=>`/api/pdf/${enc(d.id)}#page=${p}`;
function toast(text,bad=false){
  const e=$('#toast');e.hidden=false;e.textContent=text;e.classList.toggle('bad',bad);
  clearTimeout(timer);timer=setTimeout(()=>e.hidden=true,bad?7500:3400);
}
function problem(msg){
  if(modal.open){
    const e=$('#modalError');e.textContent=msg;e.hidden=false;e.scrollIntoView({block:'nearest'});
  }else toast(msg,true);
}
function show(title,html,wide=false){
  modal.className=wide?'big':'';
  modal.innerHTML=`<div class="deskHead"><h2>${h(title)}</h2>${ib('close','Закрыть','close')}</div><div class="pad stack"><p id="modalError" class="warn" hidden></p>${html}</div>`;
  if(!modal.open)modal.showModal();
  modal.scrollTop=0;
}
function safeToLeave(){
  if(!dirty)return true;
  if(!confirm('Изменения в редакторе ещё не сохранены. Продолжить и сбросить их?'))return false;
  dirty=false;return true;
}
function reset(){
  current=null;spanIndex=sourceIndex=0;section=filter=search=docFilter='';merging=false;picks.clear();dirty=false;
}
async function fetchAPI(action,payload){
  const file=payload instanceof FormData;
  const res=await fetch('/api/'+action,payload===undefined?{cache:'no-store'}:{method:'POST',body:file?payload:JSON.stringify(payload),headers:file?{}:{'Content-Type':'application/json'}});
  const data=await res.json().catch(()=>null);
  if(res.ok&&action==='llm/job'&&data===null)return null;
  if(!res.ok||!data){
    const detail=data?.detail;
    throw new Error(Array.isArray(detail)?detail.map(t=>t.msg).join(' • '):detail||'Не удалось выполнить операцию. Проверьте локальный сервер.');
  }
  return data;
}
async function mutate(action,payload,message,onDone){
  if(busy)return;
  if(llm.locked())return problem('Редактирование станет доступно после завершения анализа.');
  busy=true;$('#spinner').hidden=false;
  const container=modal.open?modal:$('#workspace');
  container.inert=true;$('#bar').inert=true;
  try{
    const old=S;
    S=await fetchAPI(action,payload);
    dirty=false;
    if(modal.open)modal.close();
    if(onDone)onDone(old);
    render();
    if(message)toast(message);
  }catch(e){problem(e.message)}
  finally{busy=false;$('#spinner').hidden=true;container.inert=false;$('#bar').inert=false}
}
function render(){
  $('#bar').innerHTML=`<div>
    <div class="brand"><svg viewBox="0 0 38 38" aria-hidden="true"><rect width="38" height="38" rx="11" fill="#006d66"/><path d="M19 5.5C15 11 9 16.5 9 22a10 10 0 0 0 20 0c0-5.5-6-11-10-16.5" fill="#fff"/><path d="M14 21h10M14 25h6" stroke="#006d66" stroke-width="2.3" stroke-linecap="round"/></svg>Ферритин</div>
    <nav class="appNav" aria-label="Основная навигация">${Object.entries(tabs).map(([k,[t,ic]])=>`<button data-act="tab" data-v="${k}" class="${tab===k?'selected':''}" ${tab===k?'aria-current="page"':''}>${ico(ic)}${t}</button>`).join('')}</nav>
    <div class="barActions"><button type="button" class="appBtn llmLaunch" data-act="llm">${ico('chip')}Анализ с LLM<span id="llmBar" hidden></span></button>
    <div class="exportGroup">${btn('word','Скачать Word','download','primary')}<button class="appBtn primary" title="Другие форматы" aria-label="Экспорт в другие форматы" data-act="export">${ico('down')}</button></div></div>
  </div>`;
  const p=S.project;
  document.title=`${tabs[tab][0]} · ${p.title} · Ферритин`;
  $('#workspace').innerHTML=`<div class="appTitle">
    <div><div class="projectTitle"><button data-act="projects" title="Открыть или создать проект">${h(p.title)}${ico('down')}</button>${ib('settings','Настроить проект','edit')}</div>
    <div class="sub">${h(p.age)} <i></i> МКБ-10 ${h(p.icd_codes.join(', '))} <i></i> ${h(p.developer_org)}</div></div>
    <div class="group">${ib('history','История правок','clock')}${btn('upload','Загрузить PDF','upload')}${tab==='edit'?btn('manual','Добавить тезис','plus'):''}</div>
    </div><div id="view"></div>`;
  const el=$('#view');
  if(tab==='edit')drawEditor(el);
  else if(tab==='docs')drawDocs(el);
  else (tab==='graph'?window.drawGraph:window.drawReport)(el,S,openRecommendation);
  if(tab==='report'){comparisonPanel(el);llm.report(el)}
  llm.sync();
}
// Comparison belongs to this render only. Discard a late reply after navigation.
function comparisonPanel(el){
  const project=S.project.id, panel=document.createElement('section');
  panel.className='fa-panel fa-block evalPanel';
  panel.innerHTML=`<div class="evalIntro">
    <div><h3>Сравнение с ручным эталоном</h3>
      <p class="fa-note" id="goldHint">Выберите полный JSON проекта с теми же PDF. Все карточки эталона должны быть подтверждены или отклонены. Сравниваем с автоматическим результатом до правок. Файл обрабатывается локально без сохранения.</p></div>
    <form id="evaluationForm">
      <input type="file" name="gold" required accept=".json,application/json" aria-label="Ручной эталон в JSON" aria-describedby="goldHint">
      <button type="submit" class="appBtn primary">${ico('bars')}Сравнить</button>
    </form></div>
    <p hidden class="warn" role="alert"></p>
    <div id="evaluationResult" aria-live="polite"></div>
    <details class="fa-check" id="demoEvaluation"><summary>Как работает проверка на примере</summary>
      <p class="fa-note">В копии 19 демонстрационных карточек меняем восемь значений, оставляя цитаты прежними. Проверяем, какие подмены заметит алгоритм. Ваш проект и файлы останутся без изменений.</p>
      <button type="button" class="appBtn small" id="demoCheck">Проверить на примере</button>
      <div id="demoCheckResult" aria-live="polite"></div>
    </details>`;
  $('.fa-stats',el).after(panel);
  const form=$('form',panel), file=form.elements.gold, submit=$('button',form);
  const error=$('[role="alert"]',panel), result=$('#evaluationResult',panel);
  const demo=$('#demoCheck',panel), output=$('#demoCheckResult',panel);
  demo.onclick=async()=>{
    demo.disabled=true;
    output.textContent='Проверяем демонстрационные карточки…';
    try{
      const data=await fetchAPI('evaluate/demo');
      if(!panel.isConnected)return;
      output.innerHTML=`<p>По тексту цитаты и метаданным найдено <strong>${h(data.old_detected)} из ${h(data.mutations)}</strong> подмен. С проверкой содержимого карточек — <strong>${h(data.detected)} из ${h(data.mutations)}</strong>.</p>
        <p class="fa-note">Найдено цитат в исходных PDF · ${h(data.citations.found)} из ${h(data.total)}. Ошибочных предупреждений на неизменённых карточках · ${h(data.unchanged_flagged)}.</p>
        <ul>${data.cases.map(x=>`<li>${h(x.label)} · ${x.detected?'обнаружено':'пропущено'}</li>`).join('')}</ul>
        <p class="fa-note">Здесь ошибки внесены специально. Для оценки качества извлечения нужен ручной эталон.</p>`;
    }catch(e){output.textContent=e.message}
    finally{demo.disabled=false}
  };
  file.onchange=()=>{result.replaceChildren();error.hidden=true};
  form.onsubmit=async event=>{
    event.preventDefault();
    if(submit.disabled||!file.files.length)return;
    const payload=new FormData(form);
    payload.set('project_id',project);
    file.disabled=submit.disabled=true;
    error.hidden=true;
    result.textContent='Сопоставляем карточки…';
    try{
      const data=await fetchAPI('evaluate',payload);
      if(!panel.isConnected||project!==S.project.id)return;
      result.innerHTML=comparisonResult(data);
      $('#downloadEvaluation',panel).onclick=()=>{
        const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
        const a=document.createElement('a');
        a.href=url;a.download='ferritin-evaluation.json';a.click();
        setTimeout(()=>URL.revokeObjectURL(url),30000);
      };
    }catch(e){
      result.replaceChildren();
      error.textContent=e.message||'Не удалось провести сравнение. Проверьте файл эталона.';
      error.hidden=false;
    }finally{file.disabled=submit.disabled=false}
  };
}
function comparisonResult(data){
  const pct=x=>Number.isFinite(x)?x.toLocaleString('ru-RU',{style:'percent',maximumFractionDigits:1}):'—';
  const c=data.citations;
  const metrics=[['Точность',pct(data.precision)],['Полнота',pct(data.recall)],['F1',pct(data.f1)],['Цитаты на страницах',c.found+' / '+c.total]];
  const rows=(groups,names)=>Object.entries(groups).filter(([,v])=>v.gold||v.predicted).map(([k,v])=>
    `<tr><th scope="row">${h(names[k]||k)}</th><td>${h(v.gold)}</td><td>${h(v.predicted)}</td><td>${pct(v.precision)}</td><td>${pct(v.recall)}</td><td>${pct(v.f1)}</td></tr>`).join('');
  const labels={...fields,subject:'Субъект',predicate:'Отношение',object:'Объект',unsupported:'Не подтверждено при проверке',duplicate:'Повтор',source_location:'Источник или границы цитаты',quote:'Цитата не найдена',source_location:'В эталоне нет этой цитаты на этой странице',
    unsupported:'Смысл не подтверждён',duplicate:'Повтор',subject:'Субъект',predicate:'Отношение',object:'Объект',
    text:'Формулировка',direction:'Характер',kind:'Тип'};
  const misplaced=data.matches?.filter(m=>m.section_correct===false).length||0;
  const unmatched=(label,items)=>items.length?`<details class="fa-check"><summary>${label}<b>${items.length}</b></summary>
    <div class="fa-scroll">${items.map(x=>`<div class="fa-problem">${h(x.filename)} · с. ${h(x.page)} · ${h(x.id)}
      ${x.differences?.length?`<p>Расхождения · ${x.differences.map(k=>h(labels[k]||k)).join(', ')}</p>`:''}</div>`).join('')}</div></details>`:'';
  return `<dl class="runMetrics">${metrics.map(([label,v])=>`<div><dt>${label}</dt><dd>${h(v)}</dd></div>`).join('')}</dl>
    <div class="apart"><span>В эталоне ${h(data.gold)} · Извлечено ${h(data.predicted)} · Совпало ${h(data.tp)} · Без пары в эталоне ${h(data.fp)} · Пропущено ${h(data.fn)}</span>
      <button id="downloadEvaluation" type="button" class="appBtn small">${ico('download')}Скачать сравнение в JSON</button></div>
    <p class="fa-note">${misplaced?'Несовпадения раздела у найденных карточек · '+misplaced+'. ':''}Строгая проверка может пропустить верные перефразировки. Сверьте смысл расхождений с источником вручную. Прочерк означает, что метрика не вычисляется.</p>
    <details class="fa-check"><summary>По разделам и характеру утверждений</summary><div class="fa-scroll">
      <table aria-label="Сравнение по группам"><thead><tr><th scope="col">Группа</th><th scope="col">Эталон</th><th scope="col">Извлечено</th><th scope="col">Точность</th><th scope="col">Полнота</th><th scope="col">F1</th></tr></thead>
      <tbody>${rows(data.by_section,S.sections)}</tbody><tbody>${rows(data.by_direction,directions)}</tbody></table></div></details>
    ${unmatched('Карточки программы без совпадения',data.unmatched_predictions)}
    ${unmatched('Пропуски по эталону',data.unmatched_gold)}`;
}
function queueItems(){
  const q=search.trim().toLocaleLowerCase();
  return S.recommendations.filter(r=>{
    if(filter==='llm'){
      if(!cards(r).some(c=>fromLLM(c)&&(!docFilter||c.document_id===docFilter)))return false;
    }else if(filter==='warnings'){
      if(!r.issues.length&&!cards(r).some(c=>c.issues.length||!c.quote_found)&&!S.conflicts.some(c=>related(r,c)))return false;
    }else if(filter&&r.status!==filter)return false;
    if(section&&r.section!==section)return false;
    if(docFilter&&!cards(r).some(c=>c.document_id===docFilter))return false;
    return !q||[r.id,r.statement,r.comment,...cards(r).flatMap(c=>[c.text,c.quote,c.rule,fileFor(c)?.filename])].join(' ').toLocaleLowerCase().includes(q);
  });
}
function drawQueue(reveal=false){
  const list=$('#queue'),matches=queueItems();
  list.innerHTML=matches.map((r,i)=>{
    const c=cards(r)[0],d=fileFor(c);
    return `<div class="qItem ${r.id===current?'chosen':''}">${merging?`<input type="checkbox" aria-label="Выбрать ${i+1}" value="${h(r.id)}" ${picks.has(r.id)?'checked':''}>`:''}
    <button data-act="item" data-v="${h(r.id)}" aria-pressed="${r.id===current}">
      <span class="qMeta">${cards(r).some(fromLLM)?llmLabel:''}<span class="qTag cut">${h(S.sections[r.section])}</span><span class="statusDot ${h(r.status)}" title="${h(statuses[r.status])}" aria-label="${h(statuses[r.status])}"></span></span>
      <p>${h(r.statement)}</p>
      <div class="qMeta">${d?`<span class="cut">${h(d.filename)}</span><span style="flex:none">с. ${spans(c).map(part=>h(part.page)).join(', ')}${r.evidence_ids.length>1?' +'+(r.evidence_ids.length-1):''}</span>`:'Экспертное дополнение'}</div>
    </button></div>`;
  }).join('')||`<div class="empty">${S.recommendations.length?'По этим условиям ничего не найдено':'Тезисов пока нет'}</div>`;
  $('#queueTotal').textContent=matches.length;
  $('#queueActions').innerHTML=merging?`<span>Выбрано ${picks.size}</span>${btn('merge','Объединить','merge','primary small')}`:`<span>${matches.filter(r=>r.status==='pending').length} на проверке</span><button class="linkBtn" data-act="reset">Сбросить</button>`;
  if(merging)$('#queueActions button').disabled=picks.size<2;
  if(llm.locked())llm.sync();
  if(reveal){
    const row=$('.chosen',list);
    if(row){
      list.scrollTop=Math.max(0,row.offsetTop-list.offsetTop-list.clientHeight/2+row.offsetHeight/2);
      list.scrollLeft=Math.max(0,row.offsetLeft-list.offsetLeft-list.clientWidth/2+row.offsetWidth/2);
    }
  }
}
function drawEditor(el){
  let r=editor()||S.recommendations[0];current=r?.id;
  el.innerHTML=`<div class="trio">
    <aside class="sheet queueSheet">
      <div class="deskHead"><h2>Тезисы <span class="num" id="queueTotal"></span></h2><button class="linkBtn" data-act="pick">${ico(merging?'close':'merge')}${merging?'Отменить':'Объединить'}</button></div>
      <div class="queueFilter">
        <div class="searchLine">${ico('search')}<input type="search" id="filterQ" aria-label="Искать тезис" placeholder="Поиск по тексту и цитатам" value="${h(search)}"></div>
        <div class="two"><select id="filterStatus" aria-label="Статус">${Object.entries({'':'Все статусы',...statuses,warnings:'С замечаниями',llm:'Тезисы LLM'}).map(([k,v])=>option(k,v,filter)).join('')}</select>
        <select id="filterSection" aria-label="Фильтр по разделу">${option('','Все разделы',section)}${Object.entries(S.sections).map(([k,v])=>option(k,v,section)).join('')}</select></div>
        ${docFilter?`<button class="linkBtn" data-act="reset"><span class="cut">${h(byId(S.documents,docFilter)?.filename)}</span>${ico('close')}</button>`:''}
      </div>
      <div id="queue" class="qList"></div><div id="queueActions" class="qFooter"></div>
    </aside>
    <section id="editor" class="sheet"></section><aside id="source" class="sheet"></aside>
  </div>`;
  drawQueue(true);
  $('#filterQ').oninput=e=>{search=e.target.value;drawQueue()};
  $('#filterSection').onchange=e=>{section=e.target.value;drawQueue()};
  $('#filterStatus').onchange=e=>{filter=e.target.value;drawQueue()};
  $('#queue').onchange=e=>{const id=e.target.value;if(e.target.checked)picks.add(id);else picks.delete(id);drawQueue()};
  if(!r){
    $('#editor').innerHTML=`<div class="empty"><h2>Начните с источника</h2><p>Загрузите статью с текстовым слоем или выберите PDF из учебного набора.</p>${btn('upload','Выбрать PDF','upload','primary')}</div>`;
    $('#source').innerHTML=`<div class="empty"><h2>Документы · ${S.documents.length}</h2><p>Если автоматический поиск не дал результатов, добавьте карточку по цитате из текста статьи.</p>${btn('tab','Источники','papers','','docs')}</div>`;
    return;
  }
  const ev=cards(r),crit=S.quality_criteria.find(c=>c.recommendation_id===r.id);
  const conflicts=S.conflicts.filter(cf=>related(r,cf));
  const issues=[...r.issues,...ev.flatMap(c=>c.issues)];
  const levels={'':'Не задан',1:'1',2:'2',3:'3',4:'4',5:'5'};
  const approval={'':'Не задан',A:'A',B:'B',C:'C'};
  $('#editor').innerHTML=`
    <div class="deskHead"><h2>Редактор тезиса</h2>${tag(r.status)}</div>
    <form id="editForm">
      <div class="pad stack">
        <div class="apart subline"><span>${ev.some(fromLLM)?llmLabel+' ':''}${h(origins[r.origin]||r.origin)}</span><span class="cut" title="${h(r.id)}">${h(r.id)}</span></div>
        ${warning(issues)}
        ${conflicts.map(cf=>`<div class="warn"><strong>Возможное противоречие</strong><p>${h(cf.reason)}</p>${S.recommendations.filter(o=>o!==r&&related(o,cf)).map(o=>`<button type="button" class="linkBtn" data-act="openRec" data-v="${h(o.id)}">Сравнить с ${h(o.id)} ${ico('right')}</button>`).join('')}</div>`).join('')}
        ${sel('section','Раздел документа',S.sections,r.section)}
        ${ta('statement','Формулировка тезиса',r.statement,Math.min(7,Math.max(4,Math.ceil(r.statement.length/46))),'id="statement" required')}
        ${ta('comment','Комментарий',r.comment,2,'placeholder="Уточнения и обоснование правок"')}
        <div class="two">${sel('udd','УДД',levels,r.udd??'')}${sel('uur','УУР',approval,r.uur??'')}</div>
        <p class="appNote mini">Уровни доказательности и убедительности предварительные. При нехватке данных оставьте их незаданными.</p>
        ${ev.map((c,i)=>`<details class="fold"><summary>Карточка доказательства${ev.length>1?' '+(i+1):''}</summary><fieldset data-card="${h(c.id)}" class="fieldCard stack">
          <div class="apart subline"><span>${h(c.id)}</span>${tag(c.status)}</div>
          ${c.rule?`<div class="subline">Извлечение · ${h(c.rule)}</div>`:''}
          ${c.routing?`<p class="appNote mini">Раздел: ${h(c.routing)}</p>`:''}
          ${c.review?`<p class="appNote mini">Судья · ${h(c.review.model)} · ${h(c.review.verdict)}: ${h(c.review.reason)}</p>`:''}
          ${c.review?`<label><input type="checkbox" name="dismissReview"> Снять заключение с обоснованием в комментарии</label>`:''}
          ${knowledgeFields(c,levels)}
          ${ta('text','Утверждение на русском языке',c.text,3,'required')}
          <div class="two">${sel('kind','Тип',kinds,c.kind)}${sel('direction','Характер',directions,c.direction)}</div>
          ${Object.entries(fields).map(([k,t])=>ta(k,t,c[k],1,'placeholder="Нет данных"')).join('')}
          <p class="appNote mini">Если в публикации нет данных, оставьте поле пустым.</p></fieldset></details>`).join('')}
        <details class="fold" ${crit?'open':''}><summary>Критерий качества</summary><div class="stack">
          ${ta('criterion','Проверяемое действие',crit?.text||'',2,'placeholder="Выполнено… / Проведено…"')}
          ${sel('criterion_status','Статус критерия',statuses,crit?.status||'pending')}
          <p class="appNote mini">Критерий проверяют отдельно. Чтобы удалить его, очистите поле.</p>
        </div></details>
      </div>
      <div class="saveBox"><div class="apart"><span class="subline" id="saveStatus">Сохранено в проекте</span>
        ${r.status!=='pending'?`<button type="button" class="linkBtn" data-act="pending">На проверку</button>`:''}</div>
        <div class="group">${btn('save','Сохранить','save')}${btn('reject','Отклонить','close','danger')}${btn('approve','Подтвердить','check','primary')}</div>
      </div>
    </form>`;
  $('#editForm').oninput=()=>{
    dirty=true;
    $('#saveStatus').textContent='Есть несохранённые правки';
  };
  $('#editForm').onsubmit=e=>{e.preventDefault();save()};
  drawSource();
}
function bibliography(d){
  return `<dl class="bib">${[['Название',d.title],['Авторы',d.authors?.join(', ')],['Журнал',d.journal],['Год',d.year],['DOI',d.doi],['PMID',d.pmid],['Дизайн',d.design],['SHA-256',d.sha256]].map(([t,v])=>`<div><dt>${t}</dt><dd>${h(v||'Не указано')}</dd></div>`).join('')}${d.url&&/^https?:\/\//i.test(d.url)?link(d.url,'Сайт публикации'):''}</dl>`;
}
function drawSource(){
  const r=editor(),ev=cards(r);
  if(sourceIndex>=ev.length)sourceIndex=0;
  const c=ev[sourceIndex],d=fileFor(c),el=$('#source');
  if(!d){
    el.innerHTML=`<div class="deskHead"><h2>Источник</h2></div><div class="pad"><p class="neutral">Экспертное дополнение. Цитата и страница публикации к нему не приписываются.</p></div>`;
    return;
  }
  const parts=spans(c);
  if(!parts[spanIndex])spanIndex=0;
  const page=parts[spanIndex].page;
  el.innerHTML=`<div class="deskHead"><h2>Источник</h2>${link(pdfURL(d,page),'Открыть PDF')}</div>
    <div class="pad stack">
      ${ev.length>1?`<div class="apart">${ib('previous','Предыдущий источник','left')}<span>Источник ${sourceIndex+1} из ${ev.length}</span>${ib('next','Следующий источник','right')}</div>`:''}
      <div><div class="srcFile">${ico('file')} ${h(d.filename)}</div><div class="subline">Страница PDF ${h(page)} из ${d.pages} · ${h(kinds[c.kind])}</div>
        ${c.rule?`<div class="subline llmSource">${fromLLM(c)?llmLabel:'Извлечение ·'} ${h(c.rule)}</div>`:''}</div>
      <div class="stack" style="gap:8px">
      <div class="sourceFlag">${c.quote_found?ico('circle')+(parts.length>1?' Цитата найдена на нескольких страницах':' Цитата найдена на странице'):'Цитата требует проверки'}</div>
      <blockquote class="sourceQuote ${c.quote_found?'':'missing'}">${h(c.quote)}</blockquote>
      ${parts.length>1?`<div class="pageParts" aria-label="Страницы цитаты">${parts.map((part,i)=>`<button type="button" data-act="span" data-v="${i}" class="appBtn small ${spanIndex===i?'primary':''}" aria-pressed="${spanIndex===i}">Стр. ${h(part.page)}</button>`).join('')}</div>
      <div class="subline">На странице ${h(page)} · ${h(parts[spanIndex].quote)}</div>`:''}
      <p class="appNote mini">Сверьте смысл, числовые значения и условия с оригиналом.</p></div>
      <details class="fold"><summary>О публикации</summary>${bibliography(d)}</details>
    </div>
    <div class="viewer"><div class="apart"><strong>Страница ${h(page)}</strong><button type="button" class="linkBtn" data-act="zoom">${ico('search')} Увеличить</button></div>
      <button class="paper" data-act="zoom" aria-label="Увеличить страницу PDF"><img src="${h(pageURL(d,page))}" alt="Страница ${h(page)} первоисточника"></button></div>`;
}
function openRecommendation(id,index=0){
  if(!safeToLeave())return;
  if(modal.open)modal.close();
  if(!byId(S.recommendations,id))return toast('Тезис не найден',true);
  if(tab!=='edit')reset();
  current=id;spanIndex=0;sourceIndex=Number.isInteger(index)?index:0;tab='edit';render();
  if(innerWidth<=740)$('#editor').scrollIntoView({block:'start'});
  else window.scrollTo(0,0);
}


function save(status,onDone){
  const r=editor(),f=$('#editForm');
  if(!f||!f.reportValidity())return;
  const read=k=>f.elements[k].value.trim();
  const payload={
    id:r.id,statement:read('statement'),section:read('section'),comment:read('comment')||null,
    udd:Number(read('udd'))||null,uur:read('uur')||null,
    status:status||(dirty&&r.status==='approved'?'pending':r.status),
    criterion:read('criterion')||null,criterion_status:read('criterion_status'),
    dismiss_reviews:$$('[data-card]',f).filter(g=>g.querySelector('[name="dismissReview"]')?.checked).map(g=>g.dataset.card),
    cards:$$('[data-card]',f).map(group=>{
      const item={id:group.dataset.card};
      item.knowledge={};
      for(const node of group.elements){
        if(!node.name||node.name==='dismissReview')continue;
        const val=node.value.trim()||null;
        if(node.name.startsWith('kr_'))item.knowledge[node.name.slice(3)]=node.name==='kr_udd_source'?(Number(val)||null):val;
        else item[node.name]=val;
      }
      return item;
    })
  };
  if(!payload.statement||payload.cards.some(c=>!c.text))return problem('Укажите формулировку тезиса и текст каждой карточки.');
  if(payload.status!=='approved'&&payload.criterion_status==='approved')payload.criterion_status='pending';
  mutate('edit',payload,'Сохранено · '+statuses[payload.status],onDone);
}
function drawDocs(el){
  el.innerHTML=`<section class="sheet">
    <div class="deskHead"><h2>Источники <span class="num">${S.documents.length}</span></h2>
    <div class="sub">Обработано страниц ${S.processing_report.processed_pages} из ${S.processing_report.total_pages}</div></div>
    ${S.documents.map(d=>{
      const count=S.evidence_cards.filter(c=>c.document_id===d.id).length;
      return `<article class="docRow">
        <div class="pdfBadge">PDF</div>
        <div class="docName">
          <div class="group" style="margin-bottom:7px">${tag(d.status)}<span class="subline">${d.processed_pages.length} из ${d.pages} стр. · Карточек ${count}</span></div>
          <h3>${h(d.title||d.filename)}</h3>
          <div class="subline">${[d.filename,d.year,d.journal].filter(Boolean).map(h).join(' · ')}</div>
          ${warning([...(d.skipped_pages.length?['Пропущены страницы '+d.skipped_pages.join(', ')]:[]),...d.errors])}
          <details class="fold"><summary>Библиография и обработка</summary>
            ${bibliography(d)}<div class="appNote">Обработанные страницы PDF · ${h(d.processed_pages.join(', ')||'нет')}</div>
            ${btn('again','Повторить обработку','redo','small',d.id)}
          </details>
        </div>
        <div class="group docActions">
          ${d.pages?btn('llm','Анализ с LLM','chip','small llmLaunch',d.id):''}
          ${d.pages?link(pdfURL(d),'PDF','ext','appBtn small'):''}
          ${d.processed_pages.length?btn('quote','По цитате','quote','small',d.id):''}
          ${count?btn('sourceItems','Тезисы','right','small',d.id):''}
        </div></article>`;
    }).join('')||`<div class="empty">Загрузите один или несколько PDF по теме проекта.<br>${btn('upload','Выбрать PDF','upload','primary')}</div>`}
  </section>`;
}
function projects(){
  show('Мои проекты',`<div class="apart">${btn('new','Создать проект','plus','primary')}${btn('demo','Копия примера','papers')}</div>
    ${S.recordings?.length?`<div class="appNote"><strong>Сохранённые запуски Qwen</strong><div class="subline">Открываются как копия без повторного обращения к модели.</div>
      ${S.recordings.map(p=>`<button class="mItem" data-act="recording" data-v="${h(p.name)}">${h(p.title)}${ico('right')}</button>`).join('')}</div><h3>Локальные проекты</h3>`:''}
    ${S.projects.map(p=>`<button class="mItem" data-act="open" data-v="${h(p.id)}"><span>${h(p.title)}<span class="subline">${h(p.id)}${p.id===S.project.id?' · открыт':''}</span></span>${ico(p.id===S.project.id?'check':'right')}</button>`).join('')}
    <p class="appNote">Выберите проект, чтобы продолжить с последнего сохранения. Копия примера открывается как отдельный проект.</p>`);
}
function projectForm(create){
  const p=create?{title:'Железодефицитная анемия',age:'Взрослые',developer_org:'Учебная группа',icd_codes:['D50.9']}:S.project;
  show(create?'Новый проект':'Настройки проекта',`<form class="stack" id="projectForm">
    ${inp('title','Название темы',p.title)}${inp('developer_org','Организация-разработчик',p.developer_org)}
    ${sel('age','Возрастная группа',Object.fromEntries(['Взрослые','Дети','Взрослые и дети'].map(a=>[a,a])),p.age)}
    <h3>Коды МКБ-10</h3>
    ${Object.entries(S.codes).map(([v,t])=>`<label class="check"><input type="checkbox" name="icd_codes" value="${h(v)}" ${p.icd_codes.includes(v)?'checked':''}><span><strong>${h(v)}</strong> ${h(t)}</span></label>`).join('')}
    <p class="appNote mini">Учебный справочник ограничен группой D50. Демонстрационные источники подобраны для взрослых.</p>
    <button class="appBtn primary">${create?'Создать':'Сохранить'}</button></form>`);
  $('#projectForm').onsubmit=e=>{
    e.preventDefault();const f=new FormData(e.target),codes=f.getAll('icd_codes');
    if(!codes.length)return problem('Выберите хотя бы один код МКБ-10.');
    mutate(create?'project':'settings',{...Object.fromEntries(f),icd_codes:codes},create?'Проект создан':'Настройки сохранены',()=>{if(create){reset();tab='docs'}});
  };
}
function upload(){
  show('Загрузка источников',`<form class="stack" id="loadForm">
    <label class="drop">${ico('upload')}Перетащите один или несколько PDF
    <input type="file" accept=".pdf,application/pdf" name="files" multiple required></label>
    <div class="appNote mini">Нужен текстовый слой. Страницы без доступного текста будут отмечены в отчёте.</div>
    <button class="appBtn primary">Загрузить и обработать</button></form>
    ${S.available?.length?`<h3>Из учебного набора</h3>
    ${S.available.map(file=>`<button class="mItem" data-act="sample" data-v="${h(file)}"><span>${h(file)}</span>${ico('plus')}</button>`).join('')}`:''}`);
  const drop=$('.drop'),input=$('input',drop);
  drop.ondragover=e=>{e.preventDefault();drop.classList.add('over')};
  drop.ondragleave=()=>drop.classList.remove('over');
  drop.ondrop=e=>{e.preventDefault();drop.classList.remove('over');input.files=e.dataTransfer.files};
  $('#loadForm').onsubmit=e=>{
    e.preventDefault();
    if(!input.files.length||[...input.files].some(f=>!f.name.toLowerCase().endsWith('.pdf')))return problem('Выберите файлы в формате PDF.');
    mutate('upload',new FormData(e.target),'Состояние обработки показано у каждого файла',afterUpload);
  };
}
function afterUpload(){reset();tab='docs'}
function afterAdd(old){
  reset();tab='edit';
  current=S.recommendations.find(r=>!byId(old.recommendations,r.id))?.id||S.recommendations.at(-1)?.id;
}
function manual(){
  show('Экспертное дополнение',`<p class="neutral">У тезиса будет видимая отметка о происхождении. Для добавления утверждения с цитатой откройте вкладку «Источники».</p>
    <form id="manualForm" class="stack">${sel('section','Раздел',S.sections,'2')}${ta('statement','Формулировка тезиса','',4,'required')}
    ${ta('comment','Комментарий','',2)}<button class="appBtn primary">Добавить в проект</button></form>`);
  $('#manualForm').onsubmit=e=>{
    e.preventDefault();mutate('manual',Object.fromEntries(new FormData(e.target)),'Добавлено экспертное дополнение',afterAdd);
  };
}
function fromQuote(id){
  const d=byId(S.documents,id);
  show('Карточка по дословной цитате',`<h3>${h(d.filename)}</h3>
    <form id="quoteForm" class="stack">
      <div class="apart"><label>Страница PDF<select name="page" id="pageSelect">${d.processed_pages.map(v=>option(v,v)).join('')}</select></label><span id="quoteLink"></span></div>
      <pre id="quotePage" tabindex="0"></pre>
      <button type="button" class="linkBtn" id="takeQuote">Вставить выделенный текст</button>
      ${ta('quote','Цитата на языке источника','',3,'required')}
      <button type="button" class="appBtn llmLaunch" id="quoteLLM">${ico('chip')}Разобрать цитату с LLM</button>
      <div class="subline">Для анализа выберите 20–2400 символов с одной страницы. Заполнять поля ниже нужно только для ручного ввода.</div>
      ${ta('text','Одно клиническое утверждение на русском языке','',2,'required')}
      ${sel('section','Раздел',S.sections,'2')}
      <div class="two">${sel('kind','Тип',kinds,'result')}${sel('direction','Характер',directions,'descriptive')}</div>
      <button class="appBtn primary">Создать карточку и тезис</button>
    </form>`,true);
  const f=$('#quoteForm'),pre=$('#quotePage');
  async function switchPage(){
    const page=f.elements.page.value;
    $('#quoteLink').innerHTML=link(pdfURL(d,page),'Открыть PDF');
    pre.textContent='Загрузка страницы…';
    try{
      const data=await fetchAPI('text/'+enc(id)+'/'+page);
      if(f.elements.page.value===page)pre.textContent=data.text;
    }catch(e){pre.textContent=e.message}
  }
  $('#pageSelect').onchange=()=>{f.elements.quote.value='';switchPage()};switchPage();
  $('#quoteLLM').onclick=()=>{
    const excerpt=f.elements.quote.value.trim();
    if(excerpt.length<20||excerpt.length>2400||!pre.textContent.includes(excerpt))return problem('Вставьте дословный фрагмент с выбранной страницы длиной 20–2400 символов.');
    llm.open(id,{excerpt,page:Number(f.elements.page.value)});
  };
  $('#takeQuote').onmousedown=e=>e.preventDefault();
  $('#takeQuote').onclick=()=>{
    const s=window.getSelection();
    if(!s||!pre.contains(s.anchorNode)||!pre.contains(s.focusNode)||!s.toString().trim())return problem('Сначала выделите текст на странице.');
    f.elements.quote.value=s.toString().trim();$('#modalError').hidden=true;
  };
  f.onsubmit=e=>{
    e.preventDefault();
    const values=Object.fromEntries(new FormData(f));
    mutate('from_quote',{...values,page:Number(values.page),document_id:id},'Карточка создана',afterAdd);
  };
}
function history(){
  show('История правок',`<p class="appNote">Сначала показаны последние изменения. Всего записей в проекте — ${S.expert_edits.length}.</p>
    ${[...S.expert_edits].reverse().map(e=>{
      const at=new Date(e.at);
      const atText=Number.isNaN(at.valueOf())?e.at:at.toLocaleString('ru-RU');
      const label={edit:'Правка',manual:'Экспертный тезис',merge:'Объединение',from_quote:'Цитата',settings:'Настройки'}[e.action]||e.action;
      return `<details class="fold"><summary>${h(atText)} · ${h(label)} · ${h(e.target_id)}</summary><strong>До</strong><pre>${h(JSON.stringify(e.before,null,2))}</pre><strong>После</strong><pre>${h(JSON.stringify(e.after,null,2))}</pre></details>`;
    }).join('')}`,true);
}
function exportTo(ext){
  if(dirty)return toast('Сначала сохраните изменения в редакторе.',true);
  if(modal.open)modal.close();
  const l=document.createElement('a');
  l.href='/api/export/'+ext;l.download='';document.body.append(l);l.click();l.remove();
}
function formats(){
  const k=S.ontology.summary;
  const notice=k.error?h(k.error):`Двухуровневая схема: доказательств ${k.evidence}, тезисов ${k.theses}. Плоская: ${k.flat}. Неполные записи не включаются. Пропуски: ${k.gaps}.`;
  show('Выгрузить проект',`<p class="appNote mini">Сохранённая версия. ${notice}</p>${[['docx','Word · DOCX','Редактируемый черновик'],['txt','Текст · TXT','Для чтения'],['json','Проект · JSON','Связи, решения, отчёт об обработке'],['auto','Автоматический результат · JSON','До ручных правок'],...(k.error?[]:[['kr','Онтология КР · JSON','Доказательства и подтверждённые тезисы'],['flat','Плоская схема · JSON','Подтверждённые рекомендации'],['gaps','Пропуски экспорта · JSON','Каких полей не хватает по каждому ID']])].map(([ext,t,n])=>`<button class="mItem" data-act="download" data-v="${ext}"><span>${t}<span class="subline">${n}</span></span>${ico('download')}</button>`).join('')}`);
}
function zoom(){
  const c=cards(editor())[sourceIndex],d=fileFor(c);
  const part=spans(c)[spanIndex]||spans(c)[0];
  show(`Страница PDF ${part.page} из ${d.pages}`,`<div class="apart"><strong class="cut">${h(d.filename)}</strong>${link(pdfURL(d,part.page),'Открыть PDF')}</div>
    <blockquote class="sourceQuote">${h(part.quote)}</blockquote><img class="fullPage" src="${h(pageURL(d,part.page))}" alt="Первоисточник">`,true);
}
function merge(){
  if(picks.size<2)return;
  if(!safeToLeave())return;
  const ids=[...picks];
  show('Объединить выбранные тезисы',`<p class="neutral">Сверьте группы, условия и числовые значения. После объединения проверьте итоговую формулировку и все привязанные источники.</p>
    ${ids.map(id=>`<p class="appNote">${h(byId(S.recommendations,id)?.statement)}</p>`).join('')}
    ${btn('confirmMerge','Объединить и проверить','merge','primary')}`);
}
function click(act,v){
  switch(act){
    case 'llm':llm.open(v);break;
    case 'span':spanIndex=Number(v);drawSource();break;
    case 'close':modal.close();break;
    case 'tab':if(tab!==v&&safeToLeave()){tab=v;render()} break;
    case 'item':
      if(merging){if(picks.has(v))picks.delete(v);else picks.add(v);drawQueue();break}
      openRecommendation(v);break;
    case 'openRec':openRecommendation(v);break;
    case 'pick':merging=!merging;picks.clear();drawQueue();break;
    case 'merge':merge();break;
    case 'confirmMerge':mutate('merge',{ids:[...picks]},'Тезисы объединены',old=>{
      const selected=[...picks];afterAdd(old);
      const target=S.recommendations.find(r=>selected.includes(r.id));
      if(target)current=target.id;
    });break;
    case 'reset':if(safeToLeave()){search=filter=section=docFilter='';render()}break;
    case 'previous':case 'next':{
      const n=cards(editor()).length;spanIndex=0;sourceIndex=(sourceIndex+(act==='next'?1:-1)+n)%n;drawSource();break}
    case 'zoom':zoom();break;
    case 'save':save();break;
    case 'approve':save('approved');break;
    case 'pending':save('pending');break;
    case 'reject':save('rejected');break;
    case 'history':history();break;
    case 'word':exportTo('docx');break;
    case 'export':formats();break;
    case 'download':exportTo(v);break;
    case 'manual':if(safeToLeave())manual();break;
    case 'projects':if(safeToLeave())projects();break;
    case 'settings':if(safeToLeave())projectForm(false);break;
    case 'new':projectForm(true);break;
    case 'open':mutate('open',{id:v},'Проект открыт',()=>{reset();tab='edit'});break;
    case 'recording':mutate('recording',{name:v},'Открыта копия сохранённого результата',()=>{
      reset();
      const run=S.llm_runs?.at(-1), ids=new Set(run?.card_ids||[]);
      const item=S.recommendations.find(r=>r.evidence_ids.some(id=>ids.has(id)));
      tab=item?'edit':'report';
      if(item){
        current=item.id;
        sourceIndex=Math.max(0,cards(item).findIndex(c=>ids.has(c.id)));
      }
    });break;
    case 'demo':mutate('demo',{},'Создана копия примера',()=>{reset();tab='edit'});break;
    case 'upload':if(safeToLeave())upload();break;
    case 'sample':mutate('sample',{filename:v},'Проверьте состояние документа',afterUpload);break;
    case 'quote':fromQuote(v);break;
    case 'again':mutate('reprocess',{id:v},'Состояние документа обновлено');break;
    case 'sourceItems':reset();docFilter=v;tab='edit';current=queueItems()[0]?.id;render();break;
  }
}
document.addEventListener('click',e=>{
  const b=e.target.closest('[data-act]');if(!b||busy)return;
  if(!b.closest('#bar,#modal,#workspace .appTitle,#workspace .sheet'))return;
  click(b.dataset.act,b.dataset.v);
});
document.addEventListener('keydown',e=>{
  if((e.ctrlKey||e.metaKey)&&e.code==='KeyS'&&!modal.open&&tab==='edit'&&!busy){e.preventDefault();if(!llm.locked())save()}
});
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}});
// The modal may be closed during a run. Keep the job, polling and edit lock independent of its DOM.
const llm=(()=>{
  const labels={running:'Идёт анализ',completed:'Анализ завершён',partial:'Завершено частично',failed:'Ошибка анализа',cancelled:'Анализ остановлен'};
  const editActions=['projects','settings','upload','manual','pick','merge','again','quote','save','reject','approve','pending'];
  const lockTargets=['#editForm input','#editForm select','#editForm textarea','#queue input',...editActions.map(a=>'[data-act="'+a+'"]')].join(',');
  let job=null,service=null,form={},timer,revision=0,waiting='',cancelling=false,error='',completion=false;
  const running=()=>job?.status==='running';
  const locked=()=>running()||!!waiting;
  const here=j=>j&&j.project_id===S.project.id;
  const latest=()=>here(job)?job:S.llm_runs?.at(-1);
  const panel=()=>modal.open&&$('#llmPanel',modal);
  const action=(name,text,icon='',cls='')=>`<button type="button" data-llm="${name}" class="appBtn ${cls}">${icon?ico(icon):''}${h(text)}</button>`;
  const fmt=value=>Number(value||0).toLocaleString('ru-RU',{maximumFractionDigits:1});
  const progress=j=>j.total>0?Math.min(100,Math.max(0,Math.floor(j.done/j.total*100))):0;
  const statusText=j=>labels[j.status]||j.status;
  function sync(){
    const bar=$('#llmBar');
    if(!bar)return;
    bar.hidden=!locked();
    bar.textContent=running()&&job.total?progress(job)+' %':'…';
    bar.parentElement.title=running()?'Идёт анализ. Открыть ход обработки':'Дополнить проект с помощью модели';
    if(locked()){
      for(const node of $$(lockTargets,$('#workspace'))){
        if(node.disabled)continue;
        node.disabled=true;node.dataset.llmLocked='1';
      }
    }else{
      for(const node of $$('[data-llm-locked]')){node.disabled=false;delete node.dataset.llmLocked}
    }
  }
  function stats(j){
    const doc=byId(S.documents,j.document_id);
    const errors=j.errors||[],skipped=j.status==='running'?[]:(j.skipped_pages||[]);
    const stateClass={running:'pending',completed:'ok',partial:'partial',failed:'error',cancelled:'empty'}[j.status]||'empty';
    const metrics=[['Новых карточек',j.added],['Повторов',j.duplicates],['Отклонено',j.rejected],['Запросов',j.requests]];
    return `<div class="runData">
      <div class="apart"><strong class="llmFile">${h(doc?.filename||'Документ другого проекта')}</strong><span class="tag ${stateClass}">${h(statusText(j))}</span></div>
      <div class="subline">${h(j.model)} · ${j.excerpt?'Выбранный фрагмент, с. '+h(j.first):j.first===j.last?'Страница '+h(j.first):'Страницы '+h(j.first)+'–'+h(j.last)} · ${fmt(j.elapsed_seconds)} с</div>
      <div class="apart llmProgress"><span>${j.total?(j.status==='running'&&j.done<j.total?'Анализ фрагмента '+fmt(j.done+1)+' из '+fmt(j.total):'Фрагменты · '+fmt(j.done)+' из '+fmt(j.total)):j.status==='running'?'Подготовка фрагментов':'Фрагментов нет'}</span><strong>${j.total?progress(j)+' %':''}</strong></div>
      ${j.total||j.status==='running'?`<progress max="100" ${j.total?'value="'+progress(j)+'"':''} aria-label="Обработка фрагментов"></progress>`:''}
      <dl class="runMetrics">${metrics.map(([k,v])=>`<div><dt>${k}</dt><dd>${fmt(v)}</dd></div>`).join('')}</dl>
      <p class="subline">Токены · на входе ${fmt(j.input_tokens)}, на выходе ${fmt(j.output_tokens)}</p>
      ${j.judge?`<p class="subline">Судья: ${h(j.judge)} · проверок ${fmt(j.judged)} · замечаний и сбоев ${fmt(j.flagged)}</p>`:''}
      ${j.usage?.length?`<details class="fold"><summary>Фактические токены по фрагментам</summary>${j.usage.map(u=>`<p>№ ${u.chunk} · стр. ${h(u.pages.join(', '))} · ${u.chars} симв. · ${u.requests} зап. · вход ${u.input_tokens}, выход ${u.output_tokens}</p>`).join('')}</details>`:''}
      ${errors.length||skipped.length?`<details class="fold runIssues"><summary>Проблемы обработки · сообщений ${fmt(errors.length)}${skipped.length?' · неполных страниц '+fmt(skipped.length):''}</summary>
        ${skipped.length?`<p>Неполная обработка страниц PDF · ${h(skipped.join(', '))}</p>`:''}
        ${errors.length?`<ol>${errors.map(e=>`<li>${h(e)}</li>`).join('')}</ol>`:''}</details>`:''}
    </div>`;
  }
  function report(el){
    const j=latest(),view=$('.fa-view',el);
    if(!j||!view)return;
    const box=document.createElement('section');
    box.className='fa-panel fa-block';
    box.innerHTML='<h3>Последний анализ с LLM</h3>'+stats(j);
    view.querySelector('.fa-stats')?.after(box);
  }
  function setup(){
    const offline=!service?.available;
    return `<section class="llmSetup stack"><div><h3>${offline?'Ollama недоступна':'В Ollama нет установленных моделей'}</h3>
      <p class="appNote">${offline?'Установите и запустите Ollama на том же компьютере, что и сервер «Ферритина».':'Загрузите модель для локального анализа.'} При первом запуске выполните в терминале команду</p>
      <code>ollama pull qwen2.5:7b</code>
      <p class="appNote">Когда загрузка закончится, обновите список моделей. Обычная обработка PDF работает и без Ollama.</p></div>
      ${service?.error?`<details class="fold"><summary>Подробности подключения</summary><div class="subline">${h(service.error)}</div></details>`:''}
      <div class="apart">${link('https://ollama.com/download','Скачать Ollama')}${action('refresh','Обновить список','redo','primary')}</div>
    </section>`;
  }
  function selectForm(){
    const models=service.models;
    const docs=S.documents.filter(d=>d.pages>0);
    const d=byId(docs,form.document_id)||docs[0];
    form.model=models.includes(form.model)?form.model:models.includes(service.preferred)?service.preferred:models[0];
    if(d&&(d.id!==form.document_id||form.first===undefined))Object.assign(form,{document_id:d.id,first:1,last:d.pages,range:false});
    return `<form id="llmForm" class="stack">
      <div class="llmModel"><label>Модель извлечения<select name="model">${models.map(m=>option(m,m,form.model)).join('')}</select></label>
        <button type="button" class="appBtn" data-llm="refresh" title="Обновить список моделей" aria-label="Обновить список моделей">${ico('redo')}</button></div>
      ${sel('strategy','Классификация',{'joint':'Вместе с извлечением',separate:'Дополнительный проход по цели'},form.strategy||'joint')}
      ${sel('judge','Модель-судья',Object.fromEntries([['','Без судьи'],...models.map(m=>[m,m])]),form.judge||'')}
      <p class="appNote mini">Каждый дополнительный проход делает запрос на карточку. Судья не подтверждает медицинские утверждения автоматически.</p>
      ${service.api_host?`<div class="warn">Модели с пометкой api: передают выбранный текст или карточки на ${h(service.api_host)}. Не отправляйте персональные данные.</div>`:''}
      ${d?`<label>Документ PDF<select name="document_id" ${form.excerpt?"disabled":""}>${docs.map(doc=>option(doc.id,doc.filename+' · '+doc.pages+' стр.',d.id)).join('')}</select></label>
        ${form.excerpt?`<div class="stack"><strong>Фрагмент с. ${h(form.first)}</strong><blockquote class="sourceQuote" style="max-height:155px;overflow:auto">${h(form.excerpt)}</blockquote></div>`:''}
        <div class="llmPages" ${form.excerpt?'hidden':''}>
          <label>Объём анализа<select name="scope">${option('all','Все страницы',form.range?'range':'all')}${option('range','Диапазон',form.range?'range':'all')}</select></label>
          <div class="two" id="llmRange" ${form.range?'':'hidden'}>
          ${[['first','От'],['last','До']].map(([key,title])=>`<label>${title}<input type="number" name="${key}" min="1" max="${h(d.pages)}" step="1" required value="${h(form[key]??(key==='first'?1:d.pages))}" ${form.range?'':'disabled'}></label>`).join('')}</div>
        </div>
        <p class="appNote mini">${form.excerpt?"Только выбранный текст. ":"Для короткой пробы можно выбрать «По цитате» в источниках. "}Модель добавит новые карточки на проверку. Сохранённые правки останутся в проекте.</p>
        <button type="submit" class="appBtn primary">${ico('chip')}Запустить анализ</button>`:
      '<p class="neutral">В проекте пока нет PDF со страницами. Загрузите статью или попробуйте анализ на учебном примере.</p>'}
      <div class="llmDemo">${action('demo','Проба на примере','papers','small')}<p class="appNote mini">Создаст отдельный учебный проект с двухстраничным PDF. Текущий проект сохранится.</p></div>
    </form>`;
  }
  function bindForm(){
    const f=$('#llmForm',modal);
    if(!f)return;
    const els=f.elements;
    f.oninput=()=>{
      form.model=els.model.value;form.strategy=els.strategy.value;form.judge=els.judge.value;
      if(els.first){form.first=els.first.value;form.last=els.last.value}
    };
    f.onchange=e=>{
      const k=e.target.name;
      if(k==='document_id'||k==='scope'){
        if(k==='document_id'){
          form.document_id=els.document_id.value;
          form.first=1;form.last=byId(S.documents,form.document_id).pages;
        }else form.range=els.scope.value==='range';
        paint();$('#llmForm',modal).elements[k].focus();
      }
    };
    f.onsubmit=e=>{e.preventDefault();if(els.document_id)start(false)};
  }
  function paint(){
    sync();
    const el=panel();
    if(!el)return;
    const detailsOpen=$('.runIssues',el)?.open;
    const listScroll=$('.runIssues ol',el)?.scrollTop||0;
    const focusAction=document.activeElement?.dataset?.llm;
    const j=latest();
    const dirtyNote=dirty?`<div class="warn">Перед анализом сохраните правки текущего тезиса. Они останутся в проекте.</div>${action('save','Сохранить правки','save','primary')}`:'';
    const canShow=j&&S.evidence_cards.some(c=>c.document_id===j.document_id&&fromLLM(c));
    const result=j?`<section class="llmResult stack">${completion?'':'<h3>Последний анализ с LLM</h3>'}${stats(j)}
      ${canShow&&!dirty?action('view','Открыть тезисы LLM','right',completion?'primary':'small'):''}
      ${completion?action('refresh','Другой анализ','redo'):''}</section>`:'';
    let body='';
    if(waiting)body=`<div class="llmWait" role="status">${ico('clock')}${h(waiting)}</div>`;
    else if(running())body=`${stats(job)}<p class="appNote mini">На CPU один фрагмент может занять несколько минут. Счётчики обновляются после ответа модели. Можно свернуть окно. Остановка действует после текущего запроса.</p>
      <div class="apart">${action('cancel',cancelling?'Останавливаем…':'Остановить анализ','stop','danger')}${action('hide','Свернуть','down')}</div>`;
    else if(completion&&j)body=result;
    else body=(dirtyNote||(!service?.available||!service.models?.length?setup():selectForm()))+result;
    el.innerHTML=body;
    if(detailsOpen&&$('.runIssues',el)){
      $('.runIssues',el).open=true;
      const list=$('.runIssues ol',el);if(list)list.scrollTop=listScroll;
    }
    if(running()&&['hide','cancel'].includes(focusAction))$('[data-llm="'+focusAction+'"]',el)?.focus({preventScroll:true});
    if(cancelling&&$('[data-llm="cancel"]',el))$('[data-llm="cancel"]',el).disabled=true;
    bindForm();
    const message=$('#modalError');message.textContent=error;message.hidden=!error;
  }
  function open(id,selection=null){
    show('Анализ с LLM','<div class="stack" id="llmPanel"></div>');
    modal.classList.add('llmModal');
    if(selection)form={document_id:id,model:form.model,first:selection.page,last:selection.page,range:true,excerpt:selection.excerpt};
    else if(form.excerpt||id&&id!==form.document_id)form={document_id:id,model:form.model};
    if(locked()){paint();return}
    refresh();
  }
  async function refresh(){
    if(locked())return;
    clearTimeout(timer);
    const rev=++revision;
    error='';completion=false;waiting='Проверяем доступные модели…';paint();
    try{
      const status=await fetchAPI('llm/status');
      if(rev!==revision)return;
      service=status;
      job=status.job?.status==='running'||here(status.job)?status.job:null;
    }catch(e){service={available:false,models:[],error:e.message}}
    if(rev!==revision)return;
    waiting='';paint();
    if(running())schedule();
  }
  async function start(demo){
    if(locked()||dirty||!service?.models?.includes(form.model))return;
    const d=byId(S.documents,form.document_id);
    if(!demo&&!d)return;
    const f=$('#llmForm',modal)?.elements;
    const payload={project_id:S.project.id,model:form.model,strategy:f?.strategy.value||'joint',judge:f?.judge.value||null};
    if([payload.model,payload.judge].some(m=>m?.startsWith('api:'))){
      if(!confirm('Передать выбранный текст или карточки на '+service.api_host+'? Запросы могут быть платными.'))return;
      payload.consent=true;
    }
    if(!demo){
      const first=form.range?Number(form.first):1,last=form.range?Number(form.last):d.pages;
      if(!Number.isInteger(first)||!Number.isInteger(last)||first<1||last<first||last>d.pages)return problem('Выберите страницы от 1 до '+d.pages+'. Начало диапазона не может быть больше конца.');
      Object.assign(payload,{document_id:d.id,first,last});
      if(form.excerpt)payload.excerpt=form.excerpt;
    }
    clearTimeout(timer);++revision;
    waiting=demo?'Создаём учебный проект…':'Запускаем модель…';error='';paint();
    try{
      job=await fetchAPI(demo?'llm/demo':'llm/start',payload);
    }catch(e){
      waiting='';error=e.message;paint();if(!panel())toast(error,true);
      return;
    }
    waiting='';
    if(!running())return finish();
    if(demo){
      try{await reload()}catch(e){error=e.message}
    }
    paint();schedule();
  }
  async function reload(){
    const updated=await fetchAPI('state');
    if(dirty)throw new Error('Сохраните текущие правки, чтобы увидеть новые тезисы.');
    if(updated.project.id!==S.project.id){
      reset();tab='edit';form={model:job?.model};
    }
    S=updated;
    render();
  }
  async function finish(){
    clearTimeout(timer);++revision;
    waiting='Обновляем проект…';cancelling=false;completion=true;paint();
    try{
      await reload();
      job=here(job)?job:S.llm_runs?.at(-1)||null;
      error='';
    }catch(e){error=e.message}
    waiting='';paint();
    if(!panel())toast(error||(job?statusText(job)+' · новых карточек '+fmt(job.added):'Проект обновлён'),!!error||job?.status==='failed');
  }
  function schedule(delay=1300){
    clearTimeout(timer);
    timer=setTimeout(()=>resume(),delay);
  }
  async function resume(){
    if(waiting)return;
    const rev=++revision;
    try{
      const next=await fetchAPI('llm/job');
      if(rev!==revision)return;
      const wasRunning=running();
      error='';
      if(!next&&!wasRunning)return;
      job=next;
      if(running()){paint();schedule()}
      else if(wasRunning)await finish();
    }catch(e){
      if(rev!==revision||!running())return;
      error='Статус недоступен. Повторим запрос через несколько секунд. '+e.message;
      paint();schedule(3500);
    }
  }
  async function cancel(){
    if(!running()||cancelling)return;
    clearTimeout(timer);++revision;cancelling=true;paint();
    try{
      job=await fetchAPI('llm/cancel',{id:job.id});
      error='';
      if(!running())return finish();
    }catch(e){error=e.message;cancelling=false}
    paint();schedule();
  }
  modal.addEventListener('click',e=>{
    const target=e.target.closest('[data-llm]');
    if(!target||!panel()||busy)return;
    switch(target.dataset.llm){
      case 'refresh':refresh();break;
      case 'demo':start(true);break;
      case 'cancel':cancel();break;
      case 'hide':modal.close();break;
      case 'save':modal.close();save(undefined,()=>queueMicrotask(()=>open()));break;
      case 'view':{
        const j=latest();if(!j||dirty||locked())return;
        modal.close();reset();filter='llm';docFilter=j.document_id;tab='edit';
        const rows=queueItems();
        current=(rows.find(r=>r.status==='pending')||rows[0])?.id;
        if(current)sourceIndex=Math.max(0,cards(editor()).findIndex(c=>fromLLM(c)&&c.document_id===docFilter));
        render();window.scrollTo(0,0);break;
      }
    }
  });
  return {open,locked,sync,report,resume};
})();
fetchAPI('state').then(data=>{S=data;render();llm.resume()}).catch(e=>{
  $('#workspace').innerHTML=`<div class="empty"><h2>Не удалось открыть проект</h2><p>${h(e.message)}</p><a href="/">Повторить</a></div>`;
});
})();

