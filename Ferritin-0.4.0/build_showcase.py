"""Build a read-only, standalone HTML snapshot of the exported project."""
from pathlib import Path
import json

from models import SECTIONS

ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / "examples"

HEADER = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Ферритин · Снимок проекта</title>
<style>
"""
LAYOUT = """
#bar .appNav button{padding-inline:10px}
.snap-mode{background:var(--pale);color:var(--teal);display:flex;gap:7px;align-items:center;padding:7px 11px;border-radius:20px;font-size:12px;font-weight:600;white-space:nowrap}
.demo-top{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:20px 0}
.demo-top h1{font-size:clamp(21px,2.2vw,30px);margin:0;letter-spacing:-.6px;overflow-wrap:anywhere;line-height:1.25}
.demo-top .sub{margin-top:6px}
.demo-top>div:last-child{color:var(--muted);font-size:13px;max-width:300px;text-align:right}
.demo-top>div:last-child b{display:block;color:var(--ink);font-weight:600}
.fa-link{color:var(--ink)}
dialog.snap{width:min(755px,94vw);overflow-wrap:anywhere}
.snap h2,.snap h3,.snap p{margin:0}
.snap h2{font-size:17px}
.snap h3{font-size:14px}
.snap-content{display:grid;gap:15px;padding:20px}
.snap-content>*{min-width:0}
.snap-body{font-size:16px;line-height:1.58}
.snap-caption,.snap-sub{display:flex;align-items:center;gap:6px 15px;flex-wrap:wrap;font-size:13px}
.snap-caption{color:var(--muted)}
.snap-tag{font-weight:600;background:#eaf3f2;color:var(--teal);padding:5px 9px;border-radius:6px}
.snap-source{display:grid;gap:10px;border-top:1px solid var(--line);padding-top:14px}
.snap-source>*{min-width:0}
.snap-source .apart{gap:8px;flex-wrap:wrap}
.snap-source .sourceQuote{max-height:none;white-space:pre-wrap}
.snap-source summary{cursor:pointer;color:var(--teal);font-size:13px}
.snap-source dl{margin-top:12px}
.snap-source dt{color:var(--muted)}
.snap-source dd{margin:0}
.snap-fields{display:grid;grid-template-columns:125px minmax(0,1fr);gap:6px 12px;font-size:13px}
.snap-sources{display:flex;gap:8px;align-items:center}
.snap-sources button{width:34px;height:34px;padding:0}.snap-sources svg{flex:none}
.snap-message{font-size:13px;color:var(--muted);border-top:1px solid var(--line);padding-top:14px}
body:has(dialog[open]){overflow:hidden}
@media(max-width:740px){
 .demo-top{display:block;padding-block:15px}
 .demo-top>div:last-child{max-width:none;text-align:left;margin-top:8px;font-size:12px}
 .demo-top>div:last-child b{display:block}
 #bar .appNav{justify-content:center;gap:38px}
 .snap-fields{grid-template-columns:1fr;gap:5px}
 .snap-fields dd{margin-bottom:5px}
 .snap-content{padding:15px}
}
@media(max-width:405px){.snap-mode svg{display:none}.snap-mode{font-size:11px;padding:6px 8px}}
</style>
</head>
<body>
<header id="bar"><div>
  <div class="brand"><svg viewBox="0 0 38 38" aria-hidden="true"><rect width="38" height="38" rx="11" fill="#006d66"/><path d="M19 5.5C15 11 9 16.5 9 22a10 10 0 0 0 20 0c0-5.5-6-11-10-16.5" fill="white"/><path d="M14 21h10M14 25h6" stroke="#006d66" stroke-width="2.3" stroke-linecap="round"/></svg>Ферритин</div>
  <nav class="appNav" aria-label="Просмотр проекта">
    <button id="graph"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="m8 11 8-5M8 13l8 5"/><circle cx="5" cy="12" r="3"/><circle cx="19" cy="5" r="3"/><circle cx="19" cy="19" r="3"/></svg>Граф</button>
    <button id="report"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 3v18h18M8 16v-4m5 4V6m5 10V9"/></svg>Отчёт</button>
  </nav>
  <div class="snap-mode"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M2 12Q12 -2 22 12Q12 26 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>Только просмотр</div>
</div></header>
<main id="workspace">
  <div class="demo-top"><div><h1></h1><div class="sub"></div></div>
    <div><b>Снимок проекта</b> Для редактирования и просмотра PDF откройте локальное приложение.</div>
  </div>
  <div id="view"></div>
</main>
<footer id="foot"><span>Учебный прототип. Требуется экспертная проверка. Не предназначен для лечения пациентов.</span><span>Автономный просмотр</span></footer>
<dialog class="snap" aria-labelledby="dialog-title">
  <div class="deskHead"><h2 id="dialog-title"></h2><button class="appBtn small" autofocus>Закрыть</button></div>
  <div class="snap-content"></div>
</dialog>
<script id="data" type="application/json">"""

CONTROLS = r"""
(() => {
  const $ = q=>document.querySelector(q);
  const s=JSON.parse($('#data').textContent), project=s.project;
  const esc=v=>String(v??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
  const byId=xs=>new Map(xs.map(x=>[x.id,x]));
  const cards=byId(s.evidence_cards),docs=byId(s.documents);
  const status={approved:'Подтверждено',pending:'На проверке',rejected:'Отклонено'};
  const source={expert:'Экспертный тезис',source:'Из источника',proposal:'Предложение системы'};
  const direction={positive:'Положительное',negative:'Отрицательное',conditional:'Условное',descriptive:'Описательное'};
  const msg=issues=>issues?.length ? `<div class="warn">${issues.map(esc).join('<br>')}</div>`:'';
  const arrow=right=>`<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="${right?'M9 6l6 6-6 6':'M15 6l-6 6 6 6'}"/></svg>`;
  $('h1').textContent=project.title;
  $('.demo-top .sub').textContent=[project.age,'МКБ-10 '+project.icd_codes.join(', '),project.developer_org].join(' · ');
  const modal=$('dialog');
  $('.deskHead button').onclick=()=>modal.close();
  modal.addEventListener('click',e=>{
    if(e.target!==modal)return;
    const rect=modal.getBoundingClientRect();
    if(e.clientX<rect.left||e.clientX>rect.right||e.clientY<rect.top||e.clientY>rect.bottom)modal.close();
  });
  function open(id,index=0){
    const i=s.recommendations.findIndex(r=>r.id===id),r=s.recommendations[i];
    if(!r)return;
    const refs=r.evidence_ids.map(k=>cards.get(k)).filter(Boolean);
    const qc=s.quality_criteria.find(item=>item.recommendation_id===id);
    $('#dialog-title').textContent='Тезис № '+(i+1);
    $('.snap-content').innerHTML=`
      <div class="snap-caption"><span class="snap-tag">${esc(status[r.status])}</span><span>${esc(source[r.origin])}</span><span>${esc(r.section)}. ${esc(s.sections[r.section])}</span></div>
      <p class="snap-body">${esc(r.statement)}</p>
      <div class="snap-caption"><span>УДД · ${esc(r.udd??'—')}</span><span>УУР · ${esc(r.uur??'—')}</span></div>
      ${r.comment?`<p><strong>Комментарий</strong> · ${esc(r.comment)}</p>`:''}
      ${qc?`<p><strong>Критерий качества</strong> · ${esc(qc.text)} <span class="muted">(${esc(status[qc.status])})</span></p>`:''}
      ${msg(r.issues)}<div class="snap-source"></div>
      <p class="snap-message">Это снимок проекта. Откройте локальное приложение, чтобы сверить цитату со страницей PDF или внести правку.</p>`;
    const box=$('.snap-source');
    function showCard(n){
      const c=refs[n],d=docs.get(c?.document_id);
      if(!c||!d){box.textContent=r.origin==='expert'?'Экспертный тезис без ссылки на публикацию.':'Карточка источника недоступна.';return;}
      const fields=[['Группа',c.population],['Возраст',c.age],['Метод',c.action],['Цель или исход',c.outcome],['Условия',c.conditions],['Доза',c.dosage],['Сроки',c.timing],['Пороги',c.thresholds],['Ограничения',c.limitations],['Направление',direction[c.direction]],['Название',d.title],['Авторы',d.authors?.join(', ')],['Год',d.year],['Журнал',d.journal],['DOI',d.doi],['PMID',d.pmid]].filter(([,v])=>v);
      box.innerHTML=`<div class="apart"><h3>Карточка ${n+1} из ${refs.length}</h3>
        ${refs.length>1?`<div class="snap-sources"><button class="appBtn small" aria-label="Предыдущая карточка" ${n===0?'disabled':''}>${arrow(false)}</button><button class="appBtn small" aria-label="Следующая карточка" ${n===refs.length-1?'disabled':''}>${arrow(true)}</button></div>`:''}</div>
        <div class="snap-caption"><b>${esc(d.filename)} · стр. ${esc(c.page)} из ${esc(d.pages)}</b><span>${c.kind==='result'?'Результат исследования':'Рекомендация авторов'}</span></div>
        <blockquote class="sourceQuote ${c.quote_found?'':'missing'}">${esc(c.quote)}</blockquote>
        <div class="sourceFlag">${c.quote_found?'Цитата найдена на странице':'Цитата требует проверки'}</div>
        <p>${esc(c.text)}</p>
        ${msg((c.issues||[]).filter(x=>!r.issues.includes(x)))}
        ${fields.length?`<details><summary>Клинические параметры и публикация</summary><dl class="snap-fields">${fields.map(([k,v])=>`<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}</dl></details>`:''}`;
      box.querySelectorAll('.snap-sources button').forEach((b,j)=>b.onclick=()=>{
        showCard(n+(j?1:-1));
        const nav=box.querySelectorAll('.snap-sources button');
        nav[nav[j].disabled?1-j:j].focus({preventScroll:true});
      });
    }
    showCard(index<refs.length?index:0);
    modal.showModal();modal.scrollTop=0;
  }
  const views={graph:window.drawGraph,report:window.drawReport};
  function render(tab){
    for(const key of Object.keys(views)){
      const b=$('#'+key);
      b.setAttribute('aria-pressed',String(tab===key));
      b.classList.toggle('selected',tab===key);
      b.onclick=()=>render(key);
    }
    views[tab]($('#view'),s,open);
    document.title=project.title+' · '+$('#'+tab).textContent+' · Ферритин';
  }
  render('graph');
})();
</script>
</body>
</html>
"""


def build(source=EXAMPLES / "project.json", target=EXAMPLES / "showcase.html"):
    data = json.loads(Path(source).read_text(encoding="utf-8"))
    data["sections"] = SECTIONS
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    assets = ROOT / "assets"
    styles = "\n".join((assets / f).read_text("utf-8") for f in ("style.css", "analytics.css"))
    code = (assets / "analytics.js").read_text("utf-8")
    # Replace the live PDF button with a plain source label for the offline viewer.
    first = code.index("  const pdf = ")
    last = code.index("\n", first)
    code = code[:first] + """  const pdf = (d,p,label) => d ? `<span class="fa-link">${h(label)}</span>` : '';""" + code[last:]
    if "/api/" in code:
        raise RuntimeError("Автономный просмотр не должен обращаться к API")
    html = HEADER + styles + LAYOUT + payload + "</script>\n<script>\n" + code + CONTROLS
    Path(target).write_text(html, encoding="utf-8")


if __name__ == "__main__":
    build()
