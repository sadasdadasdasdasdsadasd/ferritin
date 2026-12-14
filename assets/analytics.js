/* Offline views. Every path in the graph represents a real evidence link. */
(() => {
  "use strict";
  const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const num = n => n == null || !Number.isFinite(+n) ? "—" : (+n).toLocaleString("ru-RU",{maximumFractionDigits:6});
  const ratio = (a,b) => b ? Math.min(100,Math.max(0,100*a/b)) : 0;
  const pct = (a,b) => b ? num(Math.round(10*ratio(a,b))/10) + "%" : "—";
  const lookup = a => new Map(a.map(x=>[x.id,x]));
  const labels = {approved:"Подтверждено",pending:"На проверке",rejected:"Отклонено"};
  const origin = {proposal:"Предложение системы",source:"Из источника",expert:"Экспертный тезис"};
  const actions = {edit:"Редактирование",merge:"Объединение тезисов",manual:"Экспертный тезис",from_quote:"Добавление по цитате",settings:"Параметры проекта",approve:"Подтверждение",reject:"Отклонение"};
  const safeName = (map,k) => Object.hasOwn(map,k) ? map[k] : k;
  const status = k => Object.hasOwn(labels,k) ? k : "pending";
  const time = s => !s ? "" : isNaN(Date.parse(s)) ? h(s) : new Date(s).toLocaleString("ru-RU",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit",year:"numeric"});
  const icon = (d,size=16) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${d}"/></svg>`;
  const out = icon('M14 5h6v6m0-6L10 15m0-10H5a1 1 0 0 0-1 1v13a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1v-5');
  const pdf = (d,p,label) => d ? `<a class="fa-link" target="_blank" rel="noopener" href="/api/pdf/${h(encodeURIComponent(d.id))}${p?'#page='+Number(p):''}">${h(label)} ${out}</a>` : '';
  const cardPages=c=>[...new Set((c?.source_spans?.length?c.source_spans.map(s=>s.page):[c?.page]).filter(p=>Number.isInteger(p)&&p>0))];
  const pageLabel=c=>pageList(cardPages(c))||'—';
  function cardLinks(d,c){
    if(!d)return '';
    const pages=cardPages(c);
    return pages.length<2?pdf(d,c?.page,d.filename+' · стр. '+pageLabel(c)):
      `<div class="fa-span-links"><span>${h(d.filename)} · стр. ${pageLabel(c)}</span>${pages.map(p=>pdf(d,p,'Стр. '+p)).join('')}</div>`;
  }
  const empty = s => `<div class="fa-empty">${h(s)}</div>`;
  const option = (id,text) => `<option value="${h(id)}">${h(text)}</option>`;
  const editButton = (r,index=0) => `<button type="button" class="fa-button fa-primary" data-fa-index="${index}" data-fa-open="${h(r.id)}">Открыть тезис ${icon('M5 12h14m-6-6 6 6-6 6')}</button>`;
  const clickHandler = (el,cb) => el.addEventListener("click",e=>{
    const b=e.target.closest("[data-fa-open]");
    if(b)cb(b.dataset.faOpen,Number(b.dataset.faIndex||0));
  });
  const graphMemory = new Map();
  window.drawGraph = (el,state,openRecommendation) => {
    const {documents:docs,sections,evidence_cards:cards,recommendations:recs}=state;
    const dMap=lookup(docs), cMap=lookup(cards);
    const data=recs.flatMap((r,i)=>(r.evidence_ids.length ? r.evidence_ids : [null]).map(id=>{
      const c=cMap.get(id), d=dMap.get(c?.document_id);
      return {r,c,d,id,i,key:JSON.stringify([r.id,id])};
    }));
    el.innerHTML=`<div class="fa-view">
      <div class="fa-heading"><h2>Граф связей</h2><span>${docs.length} PDF · Карточек ${cards.length} · Тезисов ${recs.length}</span></div>
      <section class="fa-panel fa-network">
        <div class="fa-toolbar">
          <label class="fa-search">${icon('M17 17l5 5M11 3a8 8 0 1 0 .01 0',18)}<input type="search" aria-label="Поиск в графе" placeholder="Поиск по тезису или цитате"></label>
          <select aria-label="Источник" data-fa-doc><option value="">Все источники</option>${docs.map(d=>option(d.id,d.filename)).join('')}${data.some(x=>!x.d)?option('_manual','Без документа'):''}</select>
          <select aria-label="Раздел КР" data-fa-section><option value="">Все разделы</option>${Object.entries(sections).map(([id,t])=>option(id,id+'. '+t)).join('')}</select>
          <div class="fa-pager"><span aria-live="polite"></span><button type="button" class="fa-button" aria-label="Предыдущие связи">${icon('M15 6l-6 6 6 6')}</button><button type="button" class="fa-button" aria-label="Следующие связи">${icon('M9 6l6 6-6 6')}</button></div>
        </div>
        <div class="fa-content"></div>
      </section></div>`;
    const view=el.querySelector(".fa-view"), body=view.querySelector(".fa-content"), input=view.querySelector("input"),
      doc=view.querySelector("[data-fa-doc]"),sec=view.querySelector("[data-fa-section]"),[prev,next]=view.querySelectorAll(".fa-pager button");
    clickHandler(view,openRecommendation);
    const memory=graphMemory.get(state.project.id)||{};
    input.value=memory.q||''; doc.value=memory.doc||''; sec.value=memory.sec||'';
    const perPage=5;
    let page=memory.page||0, active=memory.key, paths=[];
    function filter(reset=true,focusKey=null) {
      if(reset) page=0;
      const q=input.value.trim().toLowerCase();
      const match=data.filter(({d,c,r})=>(!doc.value||doc.value===(d?.id||'_manual'))&&(!sec.value||sec.value===String(r.section))&&
        (!q||[r.statement,c?.text,c?.quote,c?.rule,d?.filename,d?.title,c?.action,c?.population].some(s=>s?.toLowerCase().includes(q))));
      // Include different sources in the first view, keeping the order of each document.
      const seen=new Map();
      match.forEach(x=>{x.rank=seen.get(x.d)||0; seen.set(x.d,x.rank+1);});
      paths=match.sort((a,b)=>a.rank-b.rank);
      if(focusKey){
        active=focusKey;
        page=Math.floor(paths.findIndex(x=>x.key===focusKey)/perPage);
      }
      page=Math.max(0, Math.min(page,Math.ceil(paths.length/perPage)-1));
      paint();
    }
    function paint(){
      const from=page*perPage, visible=paths.slice(from,from+perPage);
      const selected=visible.find(x=>x.key===active)||visible[0];
      active=selected?.key;
      graphMemory.set(state.project.id,{q:input.value,doc:doc.value,sec:sec.value,page,key:active});
      prev.disabled=page===0; next.disabled=from+perPage>=paths.length;
      view.querySelector(".fa-pager span").textContent=paths.length ? `${from+1}–${from+visible.length} из ${paths.length}` : 'Нет связей';
      if(!selected){body.innerHTML=empty(data.length?'По этим условиям связей нет. Измените фильтры или поисковый запрос.':'В проекте пока нет тезисов. Добавьте PDF или создайте экспертный тезис.');return;}
      const rows=visible.slice().sort((a,b)=>docs.indexOf(a.d)-docs.indexOf(b.d)||(a.c?.page||0)-(b.c?.page||0));
      const cols=[['Источник',0,16],[rows.some(x=>cardPages(x.c).length>1)?'Страницы':'Страница',20,9],['Карточка',33,21],['Тезис',58,22],['Раздел КР',84,16]];
      const rowH=74, height=rows.length*rowH;
      const layers=cols.map(()=>new Map());
      const edges=new Map();
      rows.forEach((x,j)=>{
        const {c,d,r,i}=x;
        const keys=[d?.id, c && JSON.stringify([c.document_id,cardPages(c)]),c?.id,r.id,String(r.section)];
        const vals=[[d?.year || 'PDF', d?.filename,d?.title || d?.filename],
          ['PDF','стр. '+pageLabel(c)],
          [c?.kind==='result'?'Результат исследования':'Рекомендация',c?.text],
          [`№ ${i+1} · ${labels[status(r.status)]}`,r.statement],
          ['Раздел '+r.section, sections[r.section]]];
        let last=null;
        keys.forEach((key,k)=>{
          if(key==null)return;
          let n=layers[k].get(key);
          if(!n){n={k,values:vals[k],slots:[],key:JSON.stringify([k,key]),row:j};layers[k].set(key,n);}
          n.slots.push(j);
          if(x===selected){n.on=true;n.row=j;}
          if(last){
            const edgeKey=JSON.stringify([last.key,n.key]);
            if(!edges.has(edgeKey))edges.set(edgeKey,{a:last,b:n});
            if(x===selected) edges.get(edgeKey).on=true;
          }
          last=n;
        });
      });
      let nodes='';
      layers.forEach((layer,k)=>{
        const list=Array.from(layer.values()),[,left,width]=cols[k];
        list.forEach(n=>n.y=(n.slots.reduce((a,b)=>a+b,0)/n.slots.length+.5)*rowH);
        list.sort((a,b)=>a.y-b.y);
        list.forEach((n,j)=>{
          n.y=Math.min(height-rowH/2-(list.length-1-j)*rowH,Math.max(n.y,j?list[j-1].y+rowH:rowH/2));
          const [meta,label,tip]=n.values;
          nodes+=`<button type="button" class="fa-node fa-layer-${k}${n.on?' is-current':''}" style="left:${left}%;width:${width}%;top:${n.y-31}px" data-fa-row="${n.row}" title="${h(tip||label)}" aria-pressed="${!!n.on}"><small>${h(meta)}</small><span>${h(label)}</span></button>`;
        });
      });
      const lines=[...edges.values()].sort((a,b)=>Number(!!a.on)-Number(!!b.on)).map(({a,b,on})=>{
        const x=(cols[a.k][1]+cols[a.k][2])*10, y=cols[b.k][1]*10, mid=(x+y)/2;
        return `<path d="M${x} ${a.y} C${mid} ${a.y},${mid} ${b.y},${y} ${b.y}" fill="none" stroke="${on?'#008678':'#bdcfce'}" stroke-width="${on?2.5:1.4}" vector-effect="non-scaling-stroke"/>`;
      }).join('');
      const {r,c,d,i}=selected, currentIndex=Math.max(0,r.evidence_ids.indexOf(c?.id));
      const switcher=r.evidence_ids.length<2 ? '' : `<label class="fa-switch">Карточка
        <select aria-label="Карточки этого тезиса">${r.evidence_ids.map((id,idx)=>{
          const card=cMap.get(id),file=dMap.get(card?.document_id);
          return option(idx,`${idx+1} из ${r.evidence_ids.length} · ${file?.filename || 'PDF'} · стр. ${pageLabel(card)}`);
        }).join('')}</select></label>`;
      body.innerHTML=`<div class="fa-plot">
        <div class="fa-cols">${cols.map(([label,x,w])=>`<span style="left:${x}%;width:${w}%">${label}</span>`).join('')}</div>
        <div style="position:relative;height:${height}px"><svg class="fa-edges" viewBox="0 0 1000 ${height}" preserveAspectRatio="none" aria-hidden="true">${lines}</svg>${nodes}
        ${!layers[2].size?'<div class="fa-no-source">К этим тезисам не привязаны карточки.</div>':''}</div></div>
        <div class="fa-mobile">${rows.map((x,n)=>`<button type="button" data-fa-row="${n}" aria-pressed="${x===selected}"><small>${h(x.d ? x.d.filename+' · стр. '+pageLabel(x.c) :'Без документа')} → § ${h(x.r.section)}</small><span>№ ${x.i+1}. ${h(x.r.statement)}</span></button>`).join('')}</div>
        <div class="fa-details">
          <div><div class="fa-line"><h3>Источник</h3>${cardLinks(d,c)}</div>
          ${switcher}
          ${c?`<blockquote>${h(c.quote||'Цитата не указана')}</blockquote>
          <div class="fa-line"><span class="fa-chip ${c.quote_found?'':'fa-warning'}">${c.quote_found?(cardPages(c).length>1?'Цитата найдена на нескольких страницах':'Цитата найдена на странице'):'Цитата не подтверждена'}</span>${/^Ollama/i.test(c.rule||'')?`<span>LLM · ${h(c.rule)}</span>`:''}</div>
          <details class="fa-card-text"><summary>Формулировка карточки</summary><p>${h(c.text)}</p></details>`:
          `<p>${r.origin==='expert'?'Экспертный тезис без привязки к публикации.':'Связанная карточка не найдена.'}</p>`}</div>
          <div><div class="fa-line"><h3>Тезис № ${i+1}</h3><span>${h(origin[r.origin]||'')} · ${h(sections[r.section])}</span></div>
            <p>${h(r.statement)}</p><div class="fa-line">${editButton(r,currentIndex)}<span>УДД ${h(r.udd??'—')} · УУР ${h(r.uur??'—')}</span></div></div>
        </div>`;
      const switchCard=body.querySelector('.fa-switch select');
      if(switchCard){
        switchCard.value=String(currentIndex);
        switchCard.onchange=()=>{
          const nextKey=JSON.stringify([r.id,r.evidence_ids[+switchCard.value]]);
          if(!paths.some(x=>x.key===nextKey)){doc.value='';input.value='';}
          filter(false,nextKey);
          body.querySelector('.fa-switch select')?.focus({preventScroll:true});
        };
      }
      body.querySelectorAll('[data-fa-row]').forEach(btn=>btn.onclick=()=>{
        const group=btn.parentElement.querySelectorAll('[data-fa-row]'),idx=[...group].indexOf(btn), mobile=btn.parentElement.classList.contains('fa-mobile');
        active=rows[+btn.dataset.faRow].key;
        paint();
        body.querySelectorAll((mobile?'.fa-mobile':'.fa-plot')+' [data-fa-row]')[idx]?.focus({preventScroll:true});
      });
    }
    input.oninput=doc.onchange=sec.onchange=()=>filter();
    prev.onclick=()=>{page--;paint();};next.onclick=()=>{page++;paint();};
    filter(false);
  };

  const categories=Object.keys(labels);
  const quantities=rows=>categories.map(key=>rows.filter(r=>status(r.status)===key).length);
  const bars=(values,total,classes=categories)=>`<span class="fa-bar" aria-hidden="true">${values.map((n,i)=>`<span class="fa-${classes[i]}" style="width:${ratio(n,total)}%"></span>`).join('')}</span>`;
  const pageList=pages=>{
    const ranges=[];
    [...new Set(pages)].sort((a,b)=>a-b).forEach(p=>{
      const last=ranges.at(-1);
      if(last && p===last[1]+1)last[1]=p;
      else ranges.push([p,p]);
    });
    return h(ranges.map(([a,b])=>a===b?a:a+'–'+b).join(', '));
  };
  const rowButton=(r,title)=>`<button type="button" class="fa-item" data-fa-open="${h(r.id)}"><span>${title?h(title)+' · ':''}${h(r.statement)}</span>${icon('M9 6l6 6-6 6')}</button>`;
  function history(edit,recs) {
    const before=edit.before||{},after=edit.after||{},r=recs.get(edit.target_id);
    const fields={statement:'Тезис',status:'Статус',section:'Раздел',comment:'Комментарий',udd:'УДД',uur:'УУР',text:'Текст',title:'Название',age:'Возраст',developer_org:'Разработчик',icd_codes:'МКБ-10',criterion:'Критерий',criterion_status:'Статус критерия',evidence_ids:'Карточки'};
    const changed=Object.keys(fields).filter(k=>JSON.stringify(before[k])!==JSON.stringify(after[k]));
    const readable=(k,v)=>v==null||v===''?'—':h(['status','criterion_status'].includes(k)?safeName(labels,v):Array.isArray(v)?v.join(', '):k==='criterion' && typeof v==='object' ? v.text+' ('+safeName(labels,v.status)+')':v);
    let detail=changed.map(k=>`<div><b>${fields[k]}</b> · ${readable(k,before[k])} → ${readable(k,after[k])}</div>`).join('');
    const cardFields={text:'Карточка',population:'Группа',age:'Возраст',action:'Действие',outcome:'Результат',conditions:'Условия',dosage:'Дозировка',timing:'Сроки',thresholds:'Пороги',limitations:'Ограничения',direction:'Направление',kind:'Тип'};
    const terms={positive:'Положительное',negative:'Отрицательное',conditional:'Условное',descriptive:'Описательное',result:'Результат исследования',recommendation:'Рекомендация'};
    for(const item of after.cards||[]){
      const old=(before.cards||[]).find(c=>c.id===item.id);
      if(!old) continue;
      const value=(k,v)=>readable(k,k==='direction'||k==='kind'?safeName(terms,v):v);
      for(const [field,name] of Object.entries(cardFields))if(old[field]!==item[field]){
        detail+=`<div><b>${name} · стр. ${h(item.page)}</b> · ${value(field,old[field])} → ${value(field,item[field])}</div>`;
      }
    }
    return `<details class="fa-history"><summary><time>${time(edit.at)}</time><strong>${h(safeName(actions,edit.action))}</strong> <span>${h(r?.statement||edit.target_id)}</span></summary>
    <div class="fa-changes">${detail||'Снимки до и после правки доступны в журнале проекта.'}${r?editButton(r):''}
    <details><summary>Данные правки</summary><pre>${h(JSON.stringify({before,after},null,2))}</pre></details></div></details>`;
  }
  window.drawReport = (el,state,openRecommendation) => {
    const {documents:docs,sections,evidence_cards:cards,recommendations:recs,processing_report:report,conflicts,expert_edits:edits,quality_criteria:criteria}=state;
    const count=quantities(recs), total=recs.length, recMap=lookup(recs), docMap=lookup(docs);
    const good=cards.filter(c=>c.quote_found).length;
    const groups=Object.entries(sections).map(([id,name])=>({id,name,rows:recs.filter(r=>String(r.section)===id)}));
    const max=Math.max(...groups.map(g=>g.rows.length),1);
    const cardRecs=new Map();
    recs.forEach(r=>r.evidence_ids.forEach(id=>cardRecs.set(id,r)));
    const flagged=cards.filter(c=>!c.quote_found||c.issues?.length);
    const flaggedRecs=recs.filter(r=>r.issues?.length);
    const metrics=[
      ['Страницы PDF',`${num(report.processed_pages)} <small>/ ${num(report.total_pages)}</small>`,`Покрытие · ${pct(report.processed_pages,report.total_pages)}`],
      ['Цитаты на странице',`${good} <small>/ ${cards.length}</small>`,`Доля найденных · ${pct(good,cards.length)}`],
      ['Возможные противоречия',num(conflicts.length),`Карточек с замечаниями · ${flagged.length}`],
      ['Критерии качества',num(criteria.length),`Подтверждено · ${criteria.filter(c=>c.status==='approved').length}`]
    ];
    const colors=['#008779','#e8ac4b','#c86965'];
    let offset=0;
    const segments=count.map((n,i)=>{
      const size=ratio(n,total),start=offset;
      offset+=size;
      return n?`<circle cx="60" cy="60" r="50" fill="none" stroke="${colors[i]}" stroke-width="13" pathLength="100" stroke-dasharray="${size} ${100-size}" stroke-dashoffset="${-start}"/>`:'';
    }).join('');
    const docStatus={ok:'Обработано',partial:'Частично',empty:'Без результатов',error:'Ошибка'};
    const errors=report.errors?.length ? report.errors : docs.flatMap(d=>(d.errors||[]).map(e=>d.filename+' — '+e));
    const resources=[['Общее время, с',num(report.elapsed_seconds)],['Запросы',num(report.requests)],['Входные токены',num(report.input_tokens)],['Выходные токены',num(report.output_tokens)],['Расходы, USD',state.llm_runs?.some(j=>j.cost_known===false)?'Нет тарифа':num(report.cost_usd)]];
    const documentRow=d=>{
      const ok=d.processed_pages.length, skipped=d.skipped_pages;
      return `<div class="fa-doc"><div class="fa-doc-name">${pdf(d,0,d.filename)}<small>${h(safeName(docStatus,d.status))} · Карточек ${cards.filter(c=>c.document_id===d.id).length}</small></div>
        <div class="fa-doc-progress">${bars([ok,skipped.length],d.pages,['approved','rejected'])}
          ${skipped.length?`<small>Пропущены страницы ${pageList(skipped)}</small>`:''}
          ${d.errors?.length?`<small>${h(d.errors.join(' · '))}</small>`:''}
        </div><div>${num(ok)} / ${num(d.pages)} <b>${pct(ok,d.pages)}</b></div></div>`;
    };
    const cautionRows=[
      ['Карточки с замечаниями',flagged.map(c=>{
        const r=cardRecs.get(c.id), d=docMap.get(c.document_id);
        const reasons=[...new Set([...(c.quote_found?[]:['Цитата не найдена']),...(c.issues||[])])];
        return `<div class="fa-problem">${cardLinks(d,c)}<p>${h(reasons.join(' · '))}</p>${r?rowButton(r):h(c.text)}</div>`;
      }),cards.length,'карточек'],
      ['Тезисы с замечаниями',flaggedRecs.map(r=>`<div class="fa-problem"><p>${h(r.issues.join(' · '))}</p>${rowButton(r)}</div>`),total,'тезисов'],
      ['Возможные противоречия',conflicts.map(c=>`<div class="fa-problem"><p>${h(c.reason)}</p>${[...new Set(c.evidence_ids.map(id=>cardRecs.get(id)).filter(Boolean))].map(r=>rowButton(r)).join('')}</div>`)],
      ['Ошибки обработки',errors.map(s=>`<div class="fa-problem">${h(s)}</div>`)]
    ];
    el.innerHTML=`<div class="fa-view">
      <div class="fa-heading"><h2>Отчёт по проекту</h2><span>${report.updated_at?'Обновлено · '+time(report.updated_at):''}</span></div>
      <section class="fa-panel fa-stats">${metrics.map(([title,value,note])=>`<div><span>${title}</span><strong>${value}</strong><small>${note}</small></div>`).join('')}</section>
      <div class="fa-charts">
        <section class="fa-panel fa-block"><div class="fa-line"><h3>Проверка тезисов</h3></div>
        <div class="fa-donut-row">
          <div class="fa-donut"><svg viewBox="0 0 120 120" aria-hidden="true"><circle cx="60" cy="60" r="50" fill="none" stroke="#edf2f2" stroke-width="13"/>${segments}</svg>
            <strong>${total}</strong><small>Всего</small></div>
          <div class="fa-legend">${categories.map((key,i)=>`<button type="button" data-fa-status="${key}" ${count[i]?'':'disabled'}><i class="fa-${key}"></i>${labels[key]} <b>${count[i]}</b><span>${pct(count[i],total)}</span></button>`).join('')}</div>
        </div>
        <p class="fa-note">Статус отражает решение проверяющего. Совпадение цитаты со страницей само по себе не подтверждает смысл тезиса.</p></section>
        <section class="fa-panel fa-block"><h3>Тезисы по разделам</h3>
        <div class="fa-sections">${groups.map(({id,name,rows})=>`<button type="button" data-fa-group="${h(id)}" ${rows.length?'':'disabled'} title="${h(categories.map((k,i)=>labels[k]+' · '+quantities(rows)[i]).join(', '))}"><span>${h(id)}. ${h(name)}</span>${bars(quantities(rows),max)}<b>${rows.length}</b></button>`).join('')}</div></section>
      </div>
      <section hidden class="fa-panel fa-block fa-results"></section>
      <section class="fa-panel fa-block"><div class="fa-line"><h3>Покрытие по источникам</h3><span>Обработано страниц · ${num(report.processed_pages)} из ${num(report.total_pages)}</span></div>
      ${docs.length?docs.map(documentRow).join(''):empty('В проекте пока нет документов.')}</section>
      <div class="fa-charts">
        <section class="fa-panel fa-block"><h3>Что требует внимания</h3>
          ${cautionRows.map(([name,items,base,unit])=>`<details class="fa-check"><summary>${name} <b>${items.length}</b></summary>
          ${base?`<small>${items.length} из ${base} ${unit} · ${pct(items.length,base)}</small>`:''}
          <div class="fa-scroll">${items.join('')||empty('Нет записей.')}</div></details>${base?bars([items.length],base,['notice']):''}`).join('')}
        </section>
        <section class="fa-panel fa-block"><h3>Обработка и расходы</h3>
          <div class="fa-resources">${resources.map(([label,value])=>`<div><span>${label}</span><b>${value}</b></div>`).join('')}</div>
          ${report.engine?`<p class="fa-note">Метод обработки · ${h(report.engine)}</p>`:''}</section>
      </div>
      <section class="fa-panel fa-block"><div class="fa-line"><h3>История правок</h3><span>Записей · ${edits.length}</span></div>
      <div class="fa-scroll">${edits.length?[...edits].reverse().map(e=>history(e,recMap)).join(''):empty('В этом проекте пока нет ручных изменений.')}</div></section>
    </div>`;
    const view=el.querySelector('.fa-view'), result=view.querySelector('.fa-results');
    clickHandler(view,openRecommendation);
    view.querySelectorAll('[data-fa-status],[data-fa-group]').forEach(b=>b.onclick=()=>{
      const {faStatus:key,faGroup:id}=b.dataset;
      const group=groups.find(g=>g.id===id);
      const rows=group?group.rows:recs.filter(r=>status(r.status)===key);
      result.hidden=false;
      result.innerHTML=`<div class="fa-line"><h3>${h(group?group.name:labels[key])} · ${rows.length}</h3><button type="button" class="fa-button">Свернуть ${icon('M6 6l12 12M6 18L18 6')}</button></div>
        <div class="fa-scroll">${rows.map(r=>rowButton(r,group?labels[status(r.status)]:sections[r.section])).join('')}</div>`;
      result.querySelector('.fa-button').onclick=()=>{result.hidden=true;b.focus();};
      result.scrollIntoView({block:'nearest'});
    });
  };
})();
