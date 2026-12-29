'use strict'
const $=s=>document.querySelector(s)
const icon=(name,n=20)=>`<svg width="${n}" height="${n}" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">${icons[name]}</svg>`
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c])
const pages={overview:'Обзор',cases:'Дела',graph:'Граф',forecast:'Прогноз',ask:'Помощник',risks:'Риски',accounts:'Счета',data:'Данные',crypto:'Крипто',method:'Методология',export:'Экспорт'}
const railGroups={overview:'Работа',risks:'Файл',crypto:'Дополнительно'} // с какого раздела начинается группа меню
const fmt=v=>Number(v).toLocaleString('ru-RU',{maximumFractionDigits:2,useGrouping:'always'})
const money=v=>fmt(v)+' ₸'
const date=v=>v.slice(0,10).split('-').reverse().join('.')
const time=v=>date(v)+' '+v.slice(11,16)
const count=(items,key='amount')=>items.reduce((n,t)=>n+t[key],0)
const high=t=>t.risk_score>=70
const colors=['var(--low)','var(--mid)','var(--high)']
const level=s=>s>=70?2:s>=40?1:0
const levels=['Низкий','Средний','Высокий']
const color=s=>colors[level(s)]
const dot=c=>`<i class="dot" style="--c:${c}"></i>`
const badge=s=>`<span class="badge lvl-${level(s)}">${s}</span>`
const roleClass=role=>({Источник:'r-source',Посредник:'r-middle',Сборщик:'r-hub',Получатель:'r-sink'})[role]||''
const roleChip=role=>`<span class="role-chip ${roleClass(role)}">${esc(role)}</span>`
const list=items=>`<ul>${items.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`
const option=(v,label=v)=>`<option value="${esc(v)}">${esc(label)}</option>`
const unique=a=>[...new Set(a.filter(Boolean))]
const btn=(key,title,id='',cls='')=>`<button class="${cls}" data-act="${key}" data-id="${esc(id)}">${title}</button>`
const link=(key,id)=>btn(key,esc(id),id,'link')
const modal=$('#modal'),page=$('#page')
let content,d,tx,acc,byId,byAcc,days,current,review=new Map(),focus,filename,analyzing=false,interval='day',graphMode=0,routeIndex=0,hops=1,groupIndex=0
let renderRows,gridPage,order,reverse,initialRisk=''
const ranked=(a,b)=>b.risk_score-a.risk_score||b.amount-a.amount||a.transaction_id.localeCompare(b.transaction_id)
const historyOf=id=>tx.filter(t=>[t.sender_account,t.receiver_account].includes(id)).sort((a,b)=>a.timestamp.localeCompare(b.timestamp))
const accountSelect=()=>`<select id="account" aria-label="Счёт">${acc.map(a=>option(a.account)).join('')}</select>`
const tab=(labels,selected,act)=>`<div class="tabs">${labels.map((x,i)=>btn(act,x,i,selected===i?'selected':'')).join('')}</div>`
function popup(title,body){
  modal.dataset.kind='general'
  modal.innerHTML=`<div class="heading"><h2>${title}</h2><button class="close" aria-label="Закрыть" data-act="close">${icon('close')}</button></div><div class="stack">${body}</div>`
  if(!modal.open)modal.showModal()
  modal.scrollTop=0
}
modal.onclose=()=>{modal.classList.remove('wide');if($('#story')){stopMotions();modal.innerHTML=''}if(analyzing){analyzing=false;stopEngine()}}
modal.addEventListener('mousedown',e=>{
  const box=modal.getBoundingClientRect(),inside=e.clientX>=box.left&&e.clientX<=box.right&&e.clientY>=box.top&&e.clientY<=box.bottom
  if(e.target===modal&&!inside&&!analyzing)modal.close()
})
$('#upload').innerHTML=icon('upload')+'<span class="button-text">Открыть CSV</span>'
$('#upload').ariaLabel='Открыть CSV'
// Светлый или тёмный рабочий экран: выбор остаётся в этом браузере.
const themeName={get:()=>{try{return localStorage.getItem('trace-theme')}catch{return null}},set:v=>{try{localStorage.setItem('trace-theme',v)}catch{}}}
function setTheme(dark){
  for(const el of [$('main'),modal,$('.rail'),$('.status')])el.classList.toggle('dark',dark)
  const label=dark?'Светлый экран':'Тёмный экран',button=$('#theme')
  button.innerHTML=icon('theme');button.title=button.ariaLabel=label
}
$('#theme').onclick=()=>{const dark=!$('main').classList.contains('dark');setTheme(dark);themeName.set(dark?'dark':'light')}
setTheme(themeName.get()==='dark')
function upload(){
  popup('Загрузить CSV',`<p>Файл обрабатывается в этой вкладке и остаётся на устройстве. При смене файла список проверки сбросится.</p>
    <label id="drop"><span>Перетащите CSV сюда или</span><span class="button primary">Выберите файл</span><input id="file" type="file" accept=".csv,text/csv"></label>
    <p class="muted wrap">Обязательные колонки: transaction_id, timestamp, sender_account, receiver_account, amount. Дополнительно можно указать channel, city и sender_account_age_days.</p>
    <div class="row"><a class="button" href="transactions.csv" download>Скачать пример CSV</a>${btn('demo','Открыть демо-файл')}${btn('labelled','Пример с разметкой')}</div>
    <p class="muted">Если есть колонка разметки is_suspicious, is_fraud или label, сайт посчитает точность и полноту. Пример с разметкой выдуман командой.</p>`)
  $('#file').onchange=e=>analyze(e.target.files[0])
  $('#drop').ondragover=e=>e.preventDefault()
  $('#drop').ondrop=e=>{e.preventDefault();analyze(e.dataTransfer.files[0])}
}
$('#upload').onclick=upload
const fail=msg=>popup('Ошибка загрузки',`<p class="notice warning">${esc(msg)}</p>${d?'<p class="muted">Открытый файл и отметки для проверки не изменились.</p>':''}${btn('upload','Выбрать другой файл')}`)
async function analyze(file){
  if(!file)return
  if(file.size>50*1024*1024)return fail('Размер файла превышает 50 МБ.')
  popup(esc(file.name),'<progress style="width:100%"></progress><p id="progress"></p>'+btn('close','Отмена'))
  analyzing=true
  try{
    const data=await openFile(file.name,await file.arrayBuffer(),text=>{$('#progress').textContent=text})
    analyzing=false
    if(data.error)fail(data.error)
    else start(data,file.name,false)
  }catch(e){
    if(!analyzing)return // отменено: открытый файл остаётся на экране
    analyzing=false;fail(e.message)
  }
}
async function analyzeSample(name){
  try{analyze(new File([await fetchFile(name,'arrayBuffer')],name))}catch(e){fail(e.message)}
}
async function demo(){
  try{
    const [data,texts]=await Promise.all([fetchFile('demo.json'),content||fetchFile('content.json')])
    content=texts;openDemo()
    start(data,'transactions.csv',true)
  }catch(e){console.error(e);page.innerHTML='Не удалось открыть демоданные. '+btn('demo','Повторить')}
}
const lastFile=name=>{try{const old=sessionStorage.getItem('trace-file');name?sessionStorage.setItem('trace-file',name):sessionStorage.removeItem('trace-file');return old}catch{return null}}
let lostFile=''
// Отметки аналитика живут только в этой вкладке: перед закрытием браузер переспросит.
window.addEventListener('beforeunload',e=>{if(review.size)e.preventDefault()})
function start(data,name,example){
  modal.close()
  const before=lastFile(example?'':name)
  lostFile=example&&!d&&before||'' // страницу обновили: свой файл на диске, сайт его не хранит
  tableState={}
  d=data;tx=d.tx;acc=d.accounts;filename=name;wallets=null;caseFilter={q:'',kind:'',order:'',shown:CASES_SHOWN}
  byId=new Map(tx.map(t=>[t.transaction_id,t]));byAcc=new Map(acc.map(a=>[a.account,a]))
  focus=acc[0].account;arrived=null;review.clear();graphMode=routeIndex=groupIndex=graphStep=0;hops=1;graphZoom=1;initialRisk=''
  days=unique(tx.map(t=>t.timestamp.slice(0,10))).sort()
  $('#source').innerHTML=icon('file')+`<b title="${esc(name)}">${esc(name)}</b><span>${example?'файл организаторов':btn('demo','к демо-файлу','','link')}</span>`
  $('.status').innerHTML=`<span class="local">${icon('lock',16)}Файл не покидает это устройство</span><span>${date(days[0])}${days.length>1?' - '+date(days.at(-1)):''}</span><span>${operations(tx.length)}, ${accountsWord(acc.length)}</span><span class="ethics">Высокая оценка ничего не доказывает. Решение принимает человек.</span>`
  asked='';$('#ask-field').value='';finder=TraceCommand.prepare(d,content)
  chartPicked='';go(...(current?['overview']:location.hash.slice(1).split('/')))
  if(example)setTimeout(prepareOffline,1500)
}
// Остальные файлы демо загружаются заранее: на показе связь может пропасть.
function prepareOffline(){
  if(!engine.file?.demo)return
  const {demo}=engine.file
  for(const kind of ['case','alarm','advice','answers','rules','forecast','arrival'])demo[kind]??=fetchFile('demo/'+kind+'.json').catch(()=>{delete demo[kind]})
  for(const name of ['tape','story']){import('./motion/'+name+'.js').catch(()=>{});motionStyle(name).catch(()=>{})}
}
// Адрес раздела #cases, адрес дела #cases/3: кнопка «Назад» браузера возвращает к списку.
function go(p,item=''){
  if(!d)return
  modal.close();$('#tip').hidden=true;stopMotions()
  if($('#download-status'))$('#download-status').hidden=true
  const typed=location.hash.slice(1)===[p,item].filter(Boolean).join('/')
  current=Object.hasOwn(pages,p)?p:'overview'
  item=current==='cases'&&d.cases[item-1]?String(+item):''
  document.body.dataset.page=current
  const titles={overview:['Обзор переводов',operations(tx.length)+' в файле '+filename],cases:['Дела для проверки','Подозрительные переводы, связанные между собой.'],
    graph:['Граф переводов','Кто кому платил: входящие слева, исходящие справа.'],forecast:['Прогноз: сколько времени на проверку','Как долго деньги лежат на счёте и когда уходят дальше.'],
    ask:['Помощник','Спросите о переводах обычными словами. Считает по открытому файлу, без интернета и языковой модели.'],risks:['Операции по риску','Все операции файла: сверху самая высокая оценка.'],
    accounts:['Счета','Счета из файла, их переводы и оценки.'],data:['Что в файле','Все колонки CSV, сводки по ним и поиск нужных переводов.'],crypto:['Крипто-кошельки','Возможные связи банковских счетов с кошельками из второго файла.'],
    method:['Как считается оценка','Правила, проверки и слабые места.'],export:['Экспорт','Файлы с результатами и ваш список проверки.']}
  $('h1').textContent=item?'Дело '+item:titles[current][0]
  $('.page-description').textContent=titles[current][1]
  $('#page-tools').innerHTML=current==='overview'?btn('story',icon('play')+'Как это работает, 13 секунд'):''
  const address='#'+current+(item&&'/'+item)
  // Неполный адрес исправляется на месте, иначе «Назад» возвращала бы к нему снова и снова.
  if(location.hash!==address)history[typed?'replaceState':'pushState'](null,'',address)
  $('.rail').innerHTML=Object.entries(pages).map(([key,label])=>`${railGroups[key]?`<span class="group">${railGroups[key]}</span>`:''}<a class="${key===current?'active':''}" ${key===current?'aria-current="page"':''} href="#${key}">${icon(key==='ask'?'chat':key)}${label}</a>`).join('')
  const nav=$('.rail'),active=$('.rail .active');nav.scrollLeft=active.offsetLeft-nav.clientWidth/2
  gridPage=0;order='';reverse=false
  ;({overview,cases:()=>casesPage(item),data:tables,risks:tables,accounts:tables,graph,forecast:forecastPage,ask:askPage,crypto:cryptoPage,method,export:exportsPage})[current]()
  window.scrollTo(0,0);$('main').scrollTo(0,0)
}
window.onhashchange=()=>go(...location.hash.slice(1).split('/'))
let chartMeasure='count',chartPicked=''
function chartBuckets(){
  const base=new Map()
  for(const t of tx){
    const key=t.timestamp.slice(0,10)
    if(!base.has(key))base.set(key,{key,end:key,n:0,sum:0,high:0,highSum:0})
    const a=base.get(key);a.n++;a.sum+=t.amount;if(high(t)){a.high++;a.highSum+=t.amount}
  }
  const sorted=[...base.values()].sort((a,b)=>a.key.localeCompare(b.key))
  const start=Date.parse(sorted[0].key+'T00:00:00Z'),last=Date.parse(sorted.at(-1).key+'T00:00:00Z'),span=Math.round((last-start)/86400000)+1
  const size=Math.max(interval==='week'?7:1,Math.ceil(span/65)),b=new Map()
  for(let i=0;i<span;i+=size){
    const key=new Date(start+i*86400000).toISOString().slice(0,10)
    b.set(Math.floor(i/size),{key,end:new Date(Math.min(last,start+(i+size-1)*86400000)).toISOString().slice(0,10),n:0,sum:0,high:0,highSum:0})
  }
  for(const a of sorted){
    const bucket=b.get(Math.floor((Date.parse(a.key+'T00:00:00Z')-start)/86400000/size))
    bucket.n+=a.n;bucket.sum+=a.sum;bucket.high+=a.high;bucket.highSum+=a.highSum
  }
  return {b:[...b.values()],size}
}
function plot(){
  const el=$('.plot');if(!el)return
  const {b,size}=chartBuckets(),amount=chartMeasure==='amount'
  const subtitle=document.querySelector('.activity .subheading');if(subtitle)subtitle.textContent=amount?'Объём переводов за период':'Количество операций за период'
  const vals=b.map(x=>amount?x.sum:x.n),peak=Math.max(...vals,1)
  const power=10**Math.floor(Math.log10(peak/4)),step=Math.max(amount?.01:1,Math.ceil(peak/4/power)*power),max=step*4
  const unit=amount?(max>=1e6?1e6:max>=1e3?1e3:1):1,unitTitle=amount?(unit===1e6?'млн ₸':unit===1e3?'тыс. ₸':'₸'):'операций'
  const w=Math.max(120,el.clientWidth-55),h=Math.max(100,el.clientHeight-48),pitch=w/b.length,bw=Math.max(2,Math.min(32,pitch*.66)),left=39
  let s=`<text class="axis-title" x="0" y="-12">${unitTitle}</text>`
  for(let i=0;i<=4;i++){const y=h*i/4;s+=`<path d="M0 ${y}h${w}" stroke="${i===4?'var(--edge)':'var(--line)'}"/><text text-anchor="end" x="-10" y="${y+4}">${fmt(+(step*(4-i)/unit).toFixed(2))}</text>`}
  const stride=Math.max(1,Math.ceil(b.length/7))
  b.forEach((a,i)=>{
    const x=i*pitch+(pitch-bw)/2,total=vals[i]*h/max,risk=(amount?a.highSum:a.high)*h/max
    const selected=chartPicked===a.key
    s+=`<g class="daybar ${selected?'picked':''}" role="button" tabindex="0" aria-label="${date(a.key)}: ${operations(a.n)}, высокого риска ${a.high}" data-act="chartDay" data-id="${a.key}"><rect class="bar-hover" x="${i*pitch}" y="-3" width="${pitch}" height="${h+6}" fill="${selected?'var(--accent-soft)':'transparent'}"/><rect x="${x}" y="${h-total}" width="${bw}" height="${Math.max(0,total-risk)}" fill="var(--bar)"/><rect x="${x}" y="${h-risk}" width="${bw}" height="${risk}" fill="var(--high)"/><rect x="${i*pitch}" y="-3" width="${pitch}" height="${h+6}" fill="transparent"/></g>`
    if(i%stride===0||i===b.length-1&&i%stride>stride/2)s+=`<text text-anchor="middle" x="${x+bw/2}" y="${h+25}">${date(a.key).slice(0,5)}</text>`
  })
  el.innerHTML=`<g transform="translate(${left} 20)">${s}<path id="cursor" stroke="var(--edge)"/></g>`
  const tip=$('#tip')
  function show(e,index){
    const a=b[Math.max(0,Math.min(b.length-1,index))]
    tip.hidden=false;tip.style.left=Math.max(8,Math.min(innerWidth-235,e.clientX+12))+'px';tip.style.top=Math.max(8,e.clientY-118)+'px'
    tip.innerHTML=`<b>${date(a.key)}${a.key===a.end?'':' - '+date(a.end)}</b><br>Переводов <b>${a.n}</b>, ${money(a.sum)}<br>Высокий риск <b>${a.high}</b>, ${money(a.highSum)}`
  }
  el.onpointermove=e=>show(e,Math.floor((e.clientX-el.getBoundingClientRect().left-left)/pitch))
  el.onpointerleave=()=>{tip.hidden=true}
  const picked=b.find(a=>a.key===chartPicked)
  let readout=$('#chart-readout')
  if(!readout){readout=document.createElement('div');readout.id='chart-readout';readout.setAttribute('aria-live','polite');el.after(readout)}
  readout.innerHTML=picked?`<span>${date(picked.key)}${picked.key===picked.end?'':' - '+date(picked.end)}</span><b>${amount?money(picked.sum):operations(picked.n)}</b><span>Высокий риск: ${amount?money(picked.highSum):picked.high}</span>`:
    `<span>${size>1?'Периоды по '+amountOf(size,'дню','дня','дней'):'Нажмите на столбец, чтобы увидеть подробности'}</span><b>${amount?money(count(tx)):operations(tx.length)}</b><span>За весь файл</span>`
}
window.addEventListener('resize',plot)

function overview(){
  const sum=count(tx),sizes=levels.map((_,i)=>tx.filter(t=>level(t.risk_score)===i).length),short=v=>v>=1e6?fmt(+(v/1e6).toFixed(1))+' млн ₸':money(v)
  const patterns=Object.values(d.rules).filter(r=>r.id!=='ml_anomaly').map(r=>({title:r.title,n:tx.filter(t=>high(t)&&t.rules.includes(r.id)).length})).filter(x=>x.n).sort((a,b)=>b.n-a.n).slice(0,6)
  const kinds=unique(d.cases.map(c=>c.kind)).map(k=>[k,d.cases.filter(c=>c.kind===k).length]).sort((a,b)=>b[1]-a[1])
  const kpi=(title,value,sub,href,tone='')=>`<${href?`a href="${href}"`:'div'} class="kpi ${tone}"><span>${title}</span><strong>${value}</strong><small>${sub}</small></${href?'a':'div'}>`
  page.innerHTML=`
  ${lostFile?`<div class="notice">Страница обновлена, поэтому открыт демо-файл. Сайт не хранит ваши данные: загрузите <b>${esc(lostFile)}</b> ещё раз. ${btn('upload','Загрузить','','link')}</div>`:''}
  ${d.warnings.length?'<div class="notice warning">К файлу есть замечания. <a href="#data">Проверить данные</a></div>':''}
  ${qualityLine()}
  <section class="kpis">
    ${kpi('Дел для проверки',fmt(d.cases.length),short(count(d.cases))+' в этих схемах','#cases')}
    ${kpi('Операций высокого риска',fmt(sizes[2]),fmt(+(sizes[2]*100/tx.length).toFixed(1))+'% всех переводов','#risks','is-high')}
    ${kpi('Возможных посредников',fmt(d.middlemen),'Деньги через них только проходят','#accounts')}
    ${kpi('Объём переводов',short(sum),operations(tx.length)+' за '+amountOf(days.length,'день','дня','дней'),'#data')}
    ${kpi('Счетов в файле',fmt(acc.length),fmt(acc.filter(high).length)+' с высокой оценкой','#accounts')}
  </section>
  <div class="two">
    <div><section class="panel"><div class="heading"><div><h2>С чего начать</h2><p class="subheading">Подозрительные переводы, связанные в схемы. ${decisions().size?'Порядок учитывает ваши решения.':'Самые серьёзные сверху.'}</p></div><a class="button" href="#cases">Все дела</a></div>${caseQueue()}</section>
    <section class="panel activity"><div class="heading"><div><h2>Переводы по времени</h2><p class="subheading">Количество операций за период</p></div><div class="chart-controls"><select id="measure" aria-label="Показатель графика"><option value="count">Операции</option><option value="amount">Объём, ₸</option></select><select aria-label="Интервал" id="interval"><option value="day">По дням</option><option value="week">По 7 дней</option></select></div></div>
      <svg class="plot" role="img" aria-label="Число операций за период"></svg>
      <div class="legend" style="margin-top:8px"><span>${dot('var(--bar)')}Все переводы</span><span>${dot(colors[2])}Высокий риск</span></div></section>
    <section class="queue"><div class="heading"><h2>Счета с самой высокой оценкой</h2><a class="text-link" href="#accounts">Все счета <span>${acc.length}</span></a></div>
    <div class="scroll"><table><thead><tr><th>Счёт</th><th>Оценка</th><th>Роль</th><th>Почему стоит проверить</th><th class="num">Операции</th></tr></thead><tbody>
    ${acc.slice(0,5).map(a=>`<tr data-act="account" data-id="${esc(a.account)}"><td>${link('account',a.account)}</td><td>${badge(a.risk_score)}</td><td>${roleChip(a.role)}</td><td class="reason">${esc(a.reasons[0])}</td><td class="num">${a.tx_count}</td></tr>`).join('')}
    </tbody></table></div></section>
    </div>
    <div>
      <section class="panel urgent"><h2>Сколько есть времени</h2><div id="urgent">${waiting('Считаем, как быстро уходят деньги')}</div></section>
      <section class="panel"><h2>Уровни риска</h2><div class="levels" style="margin-top:12px" aria-hidden="true">${sizes.map((n,i)=>`<i style="flex:${n};--c:${colors[i]}"></i>`).reverse().join('')}</div>
        <div class="level-list">${levels.map((name,i)=>btn('level',`${dot(colors[i])}<span>${name}, ${['0-39','40-69','70-100'][i]}</span><b>${fmt(sizes[i])}</b>`,i)).reverse().join('')}</div></section>
      ${kinds.length?`<section class="panel"><h2>Виды схем</h2><div class="kind-list">${kinds.map(([kind,n])=>btn('kind',`<span>${esc(content.kinds[kind])}</span><b>${n}</b>`,kind)).join('')}</div></section>`:''}
      <section class="panel"><h2>Что стоит за оценкой</h2><p class="subheading">Признаки в операциях высокого риска</p>
    ${patterns.length?patterns.map(p=>`<div class="pattern"><div><span>${esc(p.title)}</span><b>${p.n}</b></div><div class="pattern-track"><i style="width:${p.n/patterns[0].n*100}%"></i></div></div>`).join(''):'<p class="muted">Операций высокого риска нет.</p>'}
    <p style="margin-top:14px"><a class="text-link" href="#method">Как формируется оценка</a></p></section>
    </div>
  </div>
  ${clearedSection()}`
  bindCleared();fillUrgent()
  $('#interval').value=interval;$('#interval').onchange=e=>{interval=e.target.value;chartPicked='';plot()};$('#measure').value=chartMeasure;$('#measure').onchange=e=>{chartMeasure=e.target.value;plot()};plot();document.fonts.ready.then(plot)
}

let tableState={} // фильтры, порядок и страница каждого реестра: «Назад» возвращает к тому же месту
let accountTab=0,activeAccount='',graphStep=0,graphZoom=1
const detailHead=(title,sub='')=>`<div class="detail-head"><h3>${title}</h3>${sub?`<p>${sub}</p>`:''}</div>`
const stat=(label,value,sub='')=>`<div class="stat"><span>${label}</span><strong>${value}</strong>${sub?`<small>${sub}</small>`:''}</div>`
const empty=(title,text)=>`<div class="empty-block">${icon('file',27)}<h3>${title}</h3><p>${text}</p></div>`
const scoreCard=(score,caption)=>`<div class="score-card s-${level(score)}"><span>Оценка риска</span><div>${score}<small>/ 100</small></div><strong>${levels[level(score)]} риск</strong><div class="score-scale"><i style="width:${score}%"></i></div><p>${caption}</p></div>`
const txCols={transaction_id:'Операция',risk_score:'Риск',timestamp:'Время',sender_account:'Отправитель',receiver_account:'Получатель',amount:'Сумма, ₸'}
const accCols={account:'Счёт',risk_score:'Риск',role:'Роль',received_sum:'Получено, ₸',sent_sum:'Отправлено, ₸',tx_count:'Операций',reasons:'Причины оценки'}
function table(items,cols=txCols,sortable=false){
  const isAcc='account' in cols,action=isAcc?'account':'tx'
  function cell(t,k){
    if(k==='transaction_id'||k==='account')return link(action,t[k])
    if(k==='risk_score')return badge(t[k])
    if(k==='role')return roleChip(t[k])
    if(k==='timestamp')return `<span class="date-cell">${cols===csvCols?fullTime(t[k]):time(t[k])}</span>`
    if(k==='sender_account'||k==='receiver_account')return link('account',t[k])
    if(k==='channel')return esc(channelName(t[k]))
    if(k==='city')return esc(cityName(t[k]))
    if(k==='reasons'&&cols===csvCols)return esc(t.reasons[0])+(t.reasons.length>1?` <small>и ещё ${t.reasons.length-1}</small>`:'')
    if(k==='sender_account_age_days')return t[k]<0?'нет данных':fmt(t[k])
    return typeof t[k]==='number'?fmt(t[k]):esc(Array.isArray(t[k])?t[k].join('; '):t[k])||'нет данных'
  }
  const numeric=k=>['amount','tx_count','sent_sum','received_sum','sender_account_age_days'].includes(k)?'num':''
  const title=(k,v)=>`${sortable?btn('sort',v+(k===order?`<i class="sort-mark ${reverse?'':'is-up'}"></i>`:''),k):v}${cols===csvCols&&csvNames[k]?`<code>${k.replaceAll('_','_<wbr>')}</code>`:''}`
  return `<div class="scroll ${cols===csvCols?'csv-table':''}"><table><thead><tr>${Object.entries(cols).map(([k,v])=>`<th class="${numeric(k)}">${title(k,v)}</th>`).join('')}</tr></thead>
    <tbody>${items.map(t=>`<tr data-act="${action}" data-id="${esc(isAcc?t.account:t.transaction_id)}">${Object.keys(cols).map(k=>k==='reasons'?`<td class="reason"><div class="clip">${cell(t,k)}</div></td>`:`<td class="${numeric(k)}">${cell(t,k)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
}
function tables(){
  const accounts=current==='accounts',data=current==='data'
  const cols=accounts?accCols:data?csvCols:{...txCols,reasons:'Причины'}
  const shownAs={channel:t=>channelName(t.channel),city:t=>cityName(t.city),sender_account:t=>t.sender_account,receiver_account:t=>t.receiver_account}
  const select=(k,title)=>`<label>${title}<select id="${k}">${option('','Все')}${unique(tx.map(shownAs[k])).sort((a,b)=>a.localeCompare(b,'ru')).map(v=>option(v)).join('')}</select></label>`
  const totals=accounts?stat('Всего счетов',fmt(acc.length),'Участники переводов')+stat('Высокий риск',acc.filter(high).length,'Оценка от 70')+stat('Возможные посредники',acc.filter(a=>a.role==='Посредник').length,'Гипотеза о роли'):
    stat('Операции',fmt(tx.length),'В загруженном файле')+stat('Высокий риск',fmt(tx.filter(high).length),'Оценка от 70')+stat('Средний риск',fmt(tx.filter(t=>level(t.risk_score)===1).length),'Оценка от 40 до 69')
  page.innerHTML=`${data?factsSection():`<section class="section-stats">${totals}</section>`}${data?`<section class="file-quality"><div class="quality-icon">${icon('file',22)}</div><div><h2>${esc(filename)}</h2><p>${d.warnings.length?'Есть предупреждения при проверке файла':'Файл проверен. Все обязательные колонки на месте.'}</p></div><span class="quality-count">${amountOf(tx.length,'корректная строка','корректные строки','корректных строк')}</span></section>${d.warnings.length?`<details class="quality-details"><summary>Предупреждения: ${d.warnings.length}</summary>${d.warnings.map(m=>`<p>${esc(m)}</p>`).join('')}${d.skipped.length?`<div class="scroll"><table><thead><tr><th>Строка</th><th>Операция</th><th>Причина</th></tr></thead><tbody>${d.skipped.map(t=>`<tr><td>${t.строка}</td><td>${esc(t.transaction_id)}</td><td>${esc(t.причина)}</td></tr>`).join('')}</tbody></table></div>`:''}</details>`:''}${breakdowns()}`:''}
    <section class="register" id="register"><div class="register-intro"><div>${detailHead(accounts?'Реестр счетов':'Реестр операций',accounts?'Откройте счёт для подробной справки.':'Выберите операцию, чтобы увидеть основания оценки.')}</div></div>
    <div class="filter-bar"><label class="search-field"><span>Поиск</span><input type="search" id="q" placeholder="${accounts?'Номер счёта или роль':'Номер операции или счёта'}"></label><label>Риск<select id="risk">${option('','Все уровни')}${option('2','Высокий (70-100)')}${option('1','Средний (40-69)')}${option('0','Низкий (0-39)')}${option('40','От 40')}</select></label>
    ${accounts?`<label>Роль<select id="role-filter">${option('','Все роли')}${unique(acc.map(a=>a.role)).sort().map(x=>option(x)).join('')}</select></label>`:''}${btn('reset','Сбросить','','reset-filter')}</div>
    ${data?`<div class="advanced-filters"><div class="filters">
    ${select('channel','Канал')}${select('city','Город')}${select('sender_account','Отправитель')}${select('receiver_account','Получатель')}
    ${[['from','Начало периода'],['to','Конец периода'],['min','Сумма от, ₸'],['max','Сумма до, ₸'],['younger','Возраст счёта от, дн.'],['older','Возраст счёта до, дн.'],['lo','Риск от'],['hi','Риск до']].map(([id,title],i)=>`<label>${title}<input id="${id}" type="${i<2?'date':'number'}" ${i<2?`min="${days[0]}" max="${days.at(-1)}"`:'min="0"'}></label>`).join('')}</div></div>`:''}
    <div id="grid"></div></section>`
  const section=current,saved=initialRisk?null:tableState[section]
  order=data?'timestamp':'risk_score';reverse=!data
  if(saved){
    for(const [id,v] of Object.entries(saved.values))if($('#'+id))$('#'+id).value=v
    ;({gridPage,order,reverse}=saved)
  }else $('#risk').value=initialRisk
  initialRisk=''
  const fields=[...page.querySelectorAll('.filter-bar input,.filter-bar select,.advanced-filters input,.advanced-filters select')]
  renderRows=()=>{
    tableState[section]={values:Object.fromEntries(fields.map(el=>[el.id,el.value])),gridPage,order,reverse}
    const value=id=>$('#'+id).value,q=value('q').trim().toLowerCase(),r=value('risk')
    const items=(accounts?acc:tx).filter(t=>{
      if(r!==''&&(r==='40'?t.risk_score<40:level(t.risk_score)!==+r))return false
      if(q&&!(accounts?[t.account,t.role]:[t.transaction_id,t.sender_account,t.receiver_account]).some(x=>x.toLowerCase().includes(q)))return false
      if(accounts&&value('role-filter')&&t.role!==value('role-filter'))return false
      if(!data)return true
      const between=(v,from,to)=>(!value(from)||v>=+value(from))&&(!value(to)||v<=+value(to)&&v>=0)
      return between(t.amount,'min','max')&&between(t.risk_score,'lo','hi')&&between(t.sender_account_age_days,'younger','older')&&t.timestamp.slice(0,10)>=value('from')&&t.timestamp.slice(0,10)<=(value('to')||'9999-12-31')&&Object.entries(shownAs).every(([k,shown])=>!value(k)||shown(t)===value(k))
    }).sort((a,b)=>{
      const diff=typeof a[order]==='number'?a[order]-b[order]:String(a[order]).localeCompare(String(b[order]),'ru')
      return (reverse?-diff:diff)||(!accounts&&order==='risk_score'?ranked(a,b):0)
    })
    const n=items.length,start=gridPage*20
    $('#grid').innerHTML=`<div class="register-count"><span>Найдено ${accounts?'счетов':'операций'} <b>${fmt(n)}</b></span><span>${accounts?'По оценке риска':money(count(items))}</span></div>${n?TABLE_SWIPE+table(items.slice(start,start+20),cols,true):empty('Ничего не найдено','Измените поиск или сбросьте фильтры.')}
    <div class="pager"><small>${n?`${start+1}-${Math.min(start+20,n)} из ${fmt(n)}`:'0 результатов'}</small><div class="row"><button data-act="prev" ${!start?'disabled':''}>Назад</button><button data-act="next" ${start+20>=n?'disabled':''}>Далее</button></div></div>`
  }
  fields.forEach(el=>el.oninput=()=>{gridPage=0;renderRows()})
  renderRows()
}
function reviewBtn(kind,id){
  return review.has(kind+id)?btn('reviews','В списке проверки'):btn('review','Отметить для проверки',kind+':'+id,'primary')
}
const caseButton=c=>c?btn('case',`Дело ${c.number}: ${esc(c.title)}`,c.number):''
function transaction(id){
  const t=byId.get(id),related=unique(t.signals.flatMap(s=>s.related)).filter(x=>x!==id)
  const alt=unique(t.rules.map(k=>d.rules[k].innocent)),checks=level(t.risk_score)?unique(t.rules.map(k=>d.rules[k].check)).slice(0,4):[]
  popup(`Операция ${esc(id)}`,`<div class="transaction-hero"><div><strong>${money(t.amount)}</strong><p>${fullTime(t.timestamp)}, канал: ${esc(channelName(t.channel))}, город: ${esc(cityName(t.city))}, возраст счёта отправителя: ${ageText(t.sender_account_age_days)}</p></div><div class="transaction-score">${badge(t.risk_score)}<span>${levels[level(t.risk_score)]} риск</span></div></div>
    <div class="payment-route"><div><span>Отправитель</span>${link('account',t.sender_account)}</div><span class="payment-line"></span><div><span>Получатель</span>${link('account',t.receiver_account)}</div></div>
    <div class="detail-actions">${caseButton(caseOf(c=>c.tids.includes(id)))}${reviewBtn('операция',id)}${btn('showGraph','Связи отправителя',t.sender_account)}</div>
    <section class="detail-section">${detailHead('Почему такая оценка')}${list(t.reasons)}${t.notes.map(n=>`<p class="soft-note">${esc(n)}</p>`).join('')}</section>
    <section class="detail-section">${detailHead('Вклад в оценку','Вклады объединяются формулой, а не складываются.')}${t.signals.length?t.signals.map(s=>`<div class="signal-item"><div><h4>${esc(d.rules[s.rule].title)}</h4><p>${esc(s.text)}</p></div><div class="contribution"><b>${fmt(s.contribution)}%</b><span><i style="width:${s.contribution}%"></i></span></div></div>`).join(''):'<p class="muted">Сработавших признаков нет.</p>'}</section>
    ${checks.length?`<section class="detail-section">${detailHead('Что проверить')}${checkList(checks)}</section>`:''}
    ${alt.length?`<section class="explanation-box">${detailHead('Возможные обычные объяснения')}${list(alt.slice(0,3))}</section>`:''}
    ${related.length?`<section class="detail-section">${detailHead('Связанные операции')}<div class="row">${related.map(x=>link('tx',x)).join('')}</div></section>`:''}`)
  modal.dataset.kind='transaction'
}
// Советы и объяснения по счёту знают, чьё это действие, поэтому приходят из анализа отдельно.
function note(id,advice){
  const a=byAcc.get(id),rows=historyOf(id).filter(t=>t.risk_score>=40).sort(ranked)
  const routes=[...d.chains,...d.cycles].filter(r=>r.some(k=>[byId.get(k).sender_account,byId.get(k).receiver_account].includes(id)))
  return {
    'Кратко':[`${a.role}, риск ${a.risk_score} из 100, ${operations(a.tx_count)}, контрагентов ${a.counterparties}`,
      `Получено ${money(a.received_sum)}, отправлено ${money(a.sent_sum)}`,...a.tags],
    'Причины оценки':a.reasons,
    'Вклад признаков':Object.entries(a.components).map(([k,v])=>k+': '+fmt(v*100)+'%'),
    'Ключевые операции':rows.slice(0,6).map(t=>`${t.transaction_id}, ${time(t.timestamp)}: ${t.sender_account} > ${t.receiver_account}, ${money(t.amount)}, риск ${t.risk_score}`),
    'Связи и цепочки':routes.slice(0,4).map(r=>[byId.get(r[0]).sender_account,...r.map(k=>byId.get(k).receiver_account)].join(' > ')),
    'Что проверить':advice.checks,
    'Возможные объяснения':advice.excuses
  }
}
function account(id,keepTab=false){
  if(!keepTab)accountTab=0
  focus=activeAccount=id
  const a=byAcc.get(id),rows=historyOf(id)
  const routes=[...d.chains,...d.cycles].filter(r=>r.some(k=>[byId.get(k).sender_account,byId.get(k).receiver_account].includes(id)))
  const body=accountTab===1?questionsTab():accountTab===0?`${a.tags.includes(d.victim.tag)?`<p class="notice">${esc(d.victim.note)}</p>`:''}<div class="account-analysis">${scoreCard(a.risk_score,'Оценка по поведению и связям в загруженном файле.')}<section class="account-reasons">${detailHead('Что привлекло внимание')}${list(a.reasons)}${a.tags.length?`<div class="tag-list">${a.tags.map(t=>`<span>${esc(t)}</span>`).join('')}</div>`:''}</section></div>
  <div class="account-detail-grid"><section class="detail-section">${detailHead('Из чего складывается риск')}${Object.entries(a.components).length?Object.entries(a.components).map(([k,v])=>`<div class="component"><div><span>${esc(k)}</span><b>${fmt(v*100)}%</b></div><div><i style="width:${v*100}%"></i></div></div>`).join(''):'<p class="muted">Других причин нет.</p>'}</section>
  <section class="detail-section">${detailHead('Что проверить')}<div id="checks">${waiting('Собираем советы')}</div></section></div>
  <section class="explanation-box" id="excuses" hidden></section>
  <p class="detail-footnote">Роль счёта это предположение по переводам. Высокая оценка не доказывает мошенничество. Решение принимает человек.</p>`:
  accountTab===2?`<div class="history-heading"><h3>${operations(rows.length)} за период</h3><p>${rows.length?time(rows[0].timestamp)+' - '+time(rows.at(-1).timestamp):''}</p></div>${table(rows,csvCols)}`:
  routes.length?routes.map((r,i)=>`<section class="account-route"><div class="split"><h3>Маршрут, ${transfers(r.length)}</h3><span class="muted">${money(byId.get(r[0]).amount)}</span></div><div class="route-account-list">${[byId.get(r[0]).sender_account,...r.map(k=>byId.get(k).receiver_account)].map(x=>`<span>${link('account',x)}</span>`).join('<i></i>')}</div><div class="row">${r.map(x=>link('tx',x)).join('')}${btn('routeOpen','Открыть маршрут',JSON.stringify(r),'route-open')}</div></section>`).join(''):
  empty('В цепочках не найден','Цепочек и круговых переводов у этого счёта нет.')
  popup(`Счёт ${esc(id)}<span class="account-role">${roleChip(a.role)}</span>`,`<div class="detail-actions">${d.cases.filter(c=>c.accounts.includes(id)).map(caseButton).join('')}${reviewBtn('счёт',id)}${btn('showGraph',icon('graph',16)+'Связи счёта',id)}${btn('pdf','Отчёт PDF',id)}${btn('accountCsv','Операции CSV',id)}</div>
    <div class="account-stats">${stat('Получено',money(a.received_sum),'Входящих операций: '+a.received_count)}${stat('Отправлено',money(a.sent_sum),'Исходящих операций: '+a.sent_count)}${stat('Контрагенты',a.counterparties,a.age_days!=null?'Возраст счёта: '+ageText(a.age_days):'Возраст счёта неизвестен')}</div>${walletNote([id])}
    ${tab(['Справка','Спросить о счёте',`История операций (${rows.length})`,`Маршруты (${routes.length})`],accountTab,'accountTab')}<div class="account-body">${body}</div>`)
  modal.dataset.kind='account'
  if(accountTab===0)showAdvice(id)
  if(accountTab===1)showAnswer()
}

function neighbours(id,n=1){
  const ids=new Set([id])
  for(let i=0;i<n;i++){
    const prev=new Set(ids)
    for(const t of tx)if(prev.has(t.sender_account)||prev.has(t.receiver_account)){ids.add(t.sender_account);ids.add(t.receiver_account)}
  }
  return tx.filter(t=>ids.has(t.sender_account)&&ids.has(t.receiver_account))
}
let graphPanX=0,graphPanY=0
// Длинный номер (например, IBAN) не помещается под узлом: остаются начало и конец.
const brief=a=>a.length>11?a.slice(0,2)+'..'+a.slice(-5):a
function diagram(rows,center='',route=null){
  const model=window.TraceGraph.build(rows,acc,{center,route:!!route,plan:route||rows}),{w,h,nodes,edges,columns,total}=model
  if(!nodes.length)return empty('Связи не найдены','В выбранной области нет переводов.')
  const positions=new Map(nodes.map(n=>[n.account,n]))
  let svg=`<svg class="network" xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img" aria-label="Граф переводов"><defs>${colors.map((c,i)=>`<marker id="m${i}" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto"><path d="M0 0L6 3L0 6Z" fill="${c}"/></marker>`).join('')}</defs>`
  if(center&&!route)for(const col of columns)svg+=`<text class="graph-column-label" x="${col.x}" y="27" text-anchor="middle">${col.label}</text>`
  for(const e of edges){
    const a=positions.get(e.a),b=positions.get(e.b),len=Math.hypot(b.x-a.x,b.y-a.y)||1,dx=(b.x-a.x)/len,dy=(b.y-a.y)/len
    const sx=a.x+24*dx,sy=a.y+24*dy,ex=b.x-28*dx,ey=b.y-28*dy
    const path=e.a===e.b?`M${a.x-10} ${a.y-13}C${a.x-60} ${a.y-85} ${a.x+60} ${a.y-85} ${a.x+10} ${a.y-14}`:
      route?`M${sx} ${sy}Q${(sx+ex)/2-18*dy} ${(sy+ey)/2+18*dx} ${ex} ${ey}`:
      `M${sx} ${sy}C${sx+(ex-sx)*.5} ${sy} ${ex-(ex-sx)*.5} ${ey} ${ex} ${ey}`
    svg+=`<path class="graph-edge" d="${path}" data-from="${esc(e.a)}" data-to="${esc(e.b)}" stroke="${color(e.score)}" stroke-width="${e.score>=70?2:1.4}" opacity="${e.score>=70?.78:.38}" fill="none" marker-end="url(#m${level(e.score)})"><title>${esc(e.a)} &gt; ${esc(e.b)}, ${money(e.amount)}, ${operations(e.count)}</title></path>`
    if(route&&e.a!==e.b){ // сумма стоит с внешней стороны дуги, в тесной цепочке выше узлов
      const gap=len<130?32:12,anchor=dy>.35?'start':dy<-.35?'end':'middle'
      svg+=`<text class="edge-amount" x="${(a.x+b.x)/2+gap*dy}" y="${(a.y+b.y)/2-gap*dx+4*Math.abs(dy)}" text-anchor="${anchor}">${money(e.amount)}</text>`
    }
  }
  for(const n of nodes){
    const r=n.selected?25:18
    const shape=({'Посредник':`<rect x="${-r*.78}" y="${-r*.78}" width="${r*1.56}" height="${r*1.56}" rx="2" transform="rotate(45)"/>`,'Сборщик':`<rect x="${-r}" y="${-r}" width="${r*2}" height="${r*2}" rx="5"/>`,'Источник':`<path d="M0 ${-r-3} ${r+2} ${r-4}H${-r-2}Z"/>`})[n.role]||`<circle r="${r}"/>`
    svg+=`<g class="graph-node ${roleClass(n.role)} ${n.selected?'is-focus':''}" data-act="account" data-id="${esc(n.account)}" transform="translate(${n.x},${n.y})" tabindex="0" role="button" aria-label="Открыть счёт ${esc(n.account)}, риск ${n.risk_score}"><title>${esc(n.account)}, ${esc(n.role)}, риск ${n.risk_score}</title>${n.selected?`<circle class="halo" r="33"/>`:''}<g class="body">${shape}</g><circle class="risk" cx="${r*.8}" cy="${-r*.8}" r="6" fill="${color(n.risk_score)}"/><text class="node-score" text-anchor="middle" y="4">${n.risk_score}</text><text class="node-name" text-anchor="middle" y="${n.selected?53:40}">${esc(brief(n.account))}</text></g>`
  }
  return svg+'</svg>'+`<div class="canvas-caption">Счетов ${nodes.length} из ${total}, ${amountOf(edges.length,'направление','направления','направлений')}${total>36?'. Показаны счета с наибольшим риском, полная история в таблице.':''}</div>`
}
function setGraphZoom(){
  const svg=$('#net svg');if(!svg)return
  if(!svg.dataset.original)svg.dataset.original=svg.getAttribute('viewBox')
  const [, ,w,h]=svg.dataset.original.split(' ').map(Number),vw=w/graphZoom,vh=h/graphZoom
  const clamp=(v,limit)=>Math.max(-limit,Math.min(limit,v))
  graphPanX=clamp(graphPanX,Math.max(0,(w-vw)/2+50));graphPanY=clamp(graphPanY,Math.max(0,(h-vh)/2+50))
  svg.setAttribute('viewBox',`${(w-vw)/2+graphPanX} ${(h-vh)/2+graphPanY} ${vw} ${vh}`)
  const reset=$('[data-act="zoomReset"]');if(reset)reset.textContent=Math.round(graphZoom*100)+'%'
}
function bindGraphInteractions(){
  const svg=$('#net svg');if(!svg)return
  let drag=null
  svg.onpointerdown=e=>{
    if(e.target.closest('.graph-node'))return
    if(graphZoom<=1)return
    const view=svg.getAttribute('viewBox').split(' ').map(Number)
    drag={x:e.clientX,y:e.clientY,panX:graphPanX,panY:graphPanY,scale:view[2]/svg.getBoundingClientRect().width}
    svg.setPointerCapture?.(e.pointerId);svg.classList.add('is-dragging')
  }
  svg.onpointermove=e=>{
    if(drag){graphPanX=drag.panX-(e.clientX-drag.x)*drag.scale;graphPanY=drag.panY-(e.clientY-drag.y)*drag.scale;setGraphZoom();return}
    const node=e.target.closest('.graph-node')
    svg.classList.toggle('has-hover',!!node)
    for(const edge of svg.querySelectorAll('.graph-edge'))edge.classList.toggle('connected',!!node&&(edge.dataset.from===node.dataset.id||edge.dataset.to===node.dataset.id))
  }
  svg.onpointerup=svg.onpointercancel=()=>{drag=null;svg.classList.remove('is-dragging')}
  svg.onpointerleave=()=>{if(!drag){svg.classList.remove('has-hover');for(const edge of svg.querySelectorAll('.connected'))edge.classList.remove('connected')}}
  svg.style.touchAction=graphZoom>1?'none':'pan-x pan-y'
}

function graph(){
  graphPanX=graphPanY=0
  const modes=['Соседи счёта','Цепочки и круги','Группы','Сообщества']
  let rows=[],controls='',center='',route=[],title='',subtitle=''
  if(!graphMode){
    center=focus;rows=neighbours(focus,hops);title='Окружение счёта';subtitle='Входящие переводы слева, исходящие справа.'
    controls=`<label class="graph-select">Счёт для анализа${accountSelect()}</label><div class="depth-field"><span>Глубина связей</span>${tab(['1 шаг','2 шага'],hops-1,'hop')}</div>`
  }else if(graphMode===1){
    const routes=[...d.chains,...d.cycles]
    if(routes.length){
      routeIndex=Math.min(routeIndex,routes.length-1);route=routes[routeIndex]
      if(!graphStep||graphStep>route.length)graphStep=route.length
      rows=route.slice(0,graphStep).map(k=>byId.get(k))
      title=routeIndex<d.chains.length?'Цепочка пересылок':'Круговой маршрут';subtitle='Последовательность переводов по времени.'
      controls=`<label class="graph-select">Выберите маршрут<select id="route" aria-label="Маршрут">${routes.map((r,i)=>option(i,`${i<d.chains.length?'Цепочка':'Круг'} от ${byId.get(r[0]).sender_account}, ${r.length} оп., ${money(byId.get(r[0]).amount)}`)).join('')}</select></label><label class="step-field">Движение денег <b id="stepnum">Шаг ${graphStep} из ${route.length}</b><input type="range" aria-label="Шаг маршрута" id="step" min="1" max="${route.length}" value="${graphStep}"></label>`
    }
  }else{
    const groups=graphMode===2?d.groups:d.communities
    if(groups.length){
      groupIndex=Math.min(groupIndex,groups.length-1)
      const group=groups[groupIndex],ids=new Set(group.accounts)
      rows=tx.filter(t=>ids.has(t.sender_account)&&ids.has(t.receiver_account)&&(graphMode===3||high(t)))
      title=graphMode===2?'Связанная группа':'Сообщество счетов'
      subtitle=graphMode===2?'Связи по операциям высокого риска.':'Метод Лувена. Само участие в сообществе не означает риск.'
      controls=`<label class="graph-select">Группа для анализа<select id="group" aria-label="Группа">${groups.map((g,i)=>option(i,`Группа ${i+1}: счетов ${g.accounts.length}, операций ${g.operations}`)).join('')}</select></label><div class="graph-group-note">${graphMode===3?fmt(+(group.share*100).toFixed(1))+'% внутренних операций высокого риска':'Объединены переводы с оценкой от 70'}</div>`
    }
  }
  const shownAccount=byAcc.get(center||rows[0]?.sender_account||focus)
  const allRouteRows=route.map(k=>byId.get(k))
  const inspector=graphMode===1&&route.length?`${detailHead('Переводы маршрута')}<div class="route-timeline">${allRouteRows.map((t,i)=>`<button class="timeline-step ${i<graphStep?'is-shown':''} ${i===graphStep-1?'is-current':''}" data-act="graphStep" data-id="${i+1}"><span class="step-index">${i+1}</span><div><b>${esc(t.sender_account)}</b><span>${esc(t.receiver_account)}</span><small>${money(t.amount)}, ${time(t.timestamp)}</small></div></button>`).join('')}</div><p class="inspector-note">Нажмите на шаг, чтобы проследить движение денег до этого перевода.</p>`:
    `${detailHead(esc(shownAccount.account))}<div class="inspector-role">${roleChip(shownAccount.role)} ${badge(shownAccount.risk_score)}</div><dl class="inspector-facts"><div><dt>Получено</dt><dd>${money(shownAccount.received_sum)}</dd></div><div><dt>Отправлено</dt><dd>${money(shownAccount.sent_sum)}</dd></div><div><dt>Контрагенты</dt><dd>${shownAccount.counterparties}</dd></div></dl><p class="inspector-reason">${esc(shownAccount.reasons[0])}</p>${btn('account','Аналитическая справка',shownAccount.account,'inspector-open')}<div class="inspector-help"><h4>Как читать граф</h4><p>Стрелка показывает направление перевода. В узле написана оценка счёта, точка рядом показывает её уровень. Связь окрашена по самой рискованной из своих операций.</p><div class="role-key">${[['Источник','треугольник'],['Посредник','ромб'],['Сборщик','квадрат'],['Получатель','круг'],['Без роли','серый круг']].map(([role,shape])=>`<span class="role-chip ${roleClass(role)}">${role}, ${shape}</span>`).join('')}</div></div>`
  page.innerHTML=`<div class="graph-modes">${tab(modes,graphMode,'graphMode')}</div><section class="graph-workspace"><div class="graph-toolbar">${controls||'<p class="muted">Таких переводов в файле нет.</p>'}</div>
  <div class="graph-layout"><section class="graph-canvas-area"><div class="canvas-heading"><div><h2>${title||modes[graphMode]}</h2><p>${subtitle}</p></div><div class="zoom-controls"><button data-act="zoomOut" aria-label="Уменьшить граф"><i class="minus"></i></button><button data-act="zoomReset" aria-label="Сбросить масштаб">100%</button><button data-act="zoomIn" aria-label="Увеличить граф">+</button></div></div><div class="graph-legend">${levels.map((l,i)=>`<span>${dot(colors[i])}${l} риск</span>`).join('')}</div>
  <div id="net" class="graph-net">${diagram(rows,center,graphMode===1?allRouteRows:null)}</div>${GRAPH_SWIPE}<div class="canvas-footer"><span>Нажмите на счёт, чтобы открыть справку</span><span id="net-total">${transfers(rows.length)}, ${money(count(rows))}</span></div></section>
  <section class="graph-inspector">${inspector}</section></div></section>
  <details class="graph-transfers"><summary>Переводы в выбранной области <span>${rows.length}</span></summary><div>${table(rows)}</div></details>`
  if(!graphMode){$('#account').value=focus;$('#account').onchange=e=>{focus=e.target.value;graphZoom=1;graph()}}
  if(graphMode===1&&route.length){
    $('#route').value=routeIndex;$('#route').onchange=e=>{routeIndex=+e.target.value;graphStep=0;graphZoom=1;graph()}
    $('#step').oninput=e=>showStep(+e.target.value)
  }
  if(graphMode>=2&&$('#group')){$('#group').value=groupIndex;$('#group').onchange=e=>{groupIndex=+e.target.value;graphZoom=1;graph()}}
  setGraphZoom();bindGraphInteractions()
  requestAnimationFrame(()=>{
    const net=$('#net');if(!net)return
    // На телефоне видна часть рисунка: маршрут читают с начала, соседей с входящих, если они есть.
    const hidden=Math.max(0,net.scrollWidth-net.clientWidth),incoming=rows.some(t=>t.receiver_account===center)
    net.scrollLeft=graphMode===1||center&&incoming?0:center?hidden:hidden/2
  })
}
// Шаг маршрута меняет только рисунок и подписи: страница остаётся на месте, ползунок можно тянуть.
function showStep(step){
  const route=[...d.chains,...d.cycles][routeIndex],all=route.map(k=>byId.get(k)),rows=all.slice(0,step),net=$('#net'),left=net.scrollLeft
  graphStep=step
  $('#step').value=step;$('#stepnum').textContent=`Шаг ${step} из ${route.length}`
  net.innerHTML=diagram(rows,'',all);net.scrollLeft=left
  $('#net-total').textContent=`${transfers(rows.length)}, ${money(count(rows))}`
  page.querySelectorAll('.timeline-step').forEach((el,i)=>{el.classList.toggle('is-shown',i<step);el.classList.toggle('is-current',i===step-1)})
  $('.graph-transfers summary span').textContent=rows.length;$('.graph-transfers>div').innerHTML=table(rows)
  setGraphZoom();bindGraphInteractions()
}
const CONFIRMED='Подозрение подтвердилось',ORDINARY='Проверено, вопросов нет'
const statuses=['На проверке',CONFIRMED,ORDINARY,'Нужна дополнительная информация']
function markForReview(kind,key){
  if(review.has(kind+key))return
  const marked=kind==='дело'?d.cases[key-1]:(kind==='счёт'?byAcc:byId).get(key)
  review.set(kind+key,{kind,id:key,name:kind==='дело'?`Дело ${key}: ${marked.title}`:key,score:marked.score??marked.risk_score,status:statuses[0],comment:'',at:new Date().toLocaleString('ru-RU')})
}
function exportsPage(){
  page.innerHTML=`<div class="export-layout"><section class="export-files">${detailHead('Результаты анализа')}<div class="download-file"><span class="download-icon">${icon('file',24)}</span><div><h3>Все оценки операций</h3><p>results.csv, ${amountOf(tx.length,'строка','строки','строк')}, две колонки</p></div>${btn('results','Скачать CSV','','primary')}</div><div class="download-file"><span class="download-icon">${icon('risks',24)}</span><div><h3>Операции высокого риска</h3><p>${operations(tx.filter(high).length)}: суммы, оценки и причины</p></div>${btn('suspicious','Скачать CSV')}</div><p class="export-note">В файлах те же оценки, что и на экране.</p></section>
  <section class="export-account">${detailHead('Отчёт по счёту')}<label>Счёт${accountSelect()}</label><div id="export-preview"></div><div class="row">${btn('pdf','Справка PDF','','primary')}${btn('accountCsv','Операции CSV')}</div></section></div>
  <section class="review-register"><div class="heading"><div>${detailHead('Список проверки')}<p>Отмечено: ${review.size}</p></div>${review.size?btn('saveReview','Скачать список CSV'):''}</div>${review.size?`<div class="scroll"><table><thead><tr><th>Объект</th><th>Риск</th><th>Статус</th><th>Комментарий</th><th></th></tr></thead><tbody>${[...review.values()].map((v,i)=>`<tr><td>${v.kind==='дело'?btn('case',esc(v.name),v.id,'link'):link(v.kind==='счёт'?'account':'tx',v.id)}<small class="review-type">${v.kind}</small></td><td>${badge(v.score)}</td><td><select aria-label="Статус ${esc(v.id)}" data-status="${i}">${statuses.map(s=>option(s)).join('')}</select></td><td><input aria-label="Комментарий ${esc(v.id)}" data-comment="${i}" placeholder="Добавить заметку" value="${esc(v.comment)}"></td><td>${btn('remove','Убрать',i,'link')}</td></tr>`).join('')}</tbody></table></div>`:empty('Список пока пуст','Откройте дело, операцию или счёт и нажмите «Отметить для проверки».')}<p class="review-footnote">Список хранится в текущей вкладке до перезагрузки или смены файла. Перед закрытием скачайте его.</p></section>`
  const preview=()=>{const a=byAcc.get(focus);$('#export-preview').innerHTML=`<div class="split"><span>${esc(a.role)}</span>${badge(a.risk_score)}</div><p>${operations(a.tx_count)}, ${amountOf(a.counterparties,'контрагент','контрагента','контрагентов')}</p>`}
  $('#account').value=focus;$('#account').onchange=e=>{focus=e.target.value;preview()};preview()
  ;[...review.values()].forEach((v,i)=>{
    const el=$(`[data-status="${i}"]`);el.value=v.status;el.onchange=()=>v.status=el.value
    $(`[data-comment="${i}"]`).oninput=e=>v.comment=e.target.value
  })
}

let lastDownloadURL=''
function downloadBlob(name,blob){
  if(lastDownloadURL)URL.revokeObjectURL(lastDownloadURL)
  const safeName=String(name).replace(/[\\/:*?"<>|\u0000-\u001f]/g,'_').slice(0,180)
  const url=URL.createObjectURL(blob);lastDownloadURL=url
  const a=document.createElement('a');a.href=url;a.download=safeName;document.body.append(a);a.click();a.remove()
  let status=$('#download-status')
  if(!status){status=document.createElement('div');status.id='download-status';status.setAttribute('role','status');document.body.append(status)}
  status.hidden=false
  status.innerHTML=`<span class="download-ready-icon">${icon('file',20)}</span><div><b>Файл готов</b><span>${esc(safeName)}</span><a href="${url}" download="${esc(safeName)}">Скачать ещё раз</a></div><button data-act="downloadClose" aria-label="Закрыть уведомление">${icon('close',16)}</button>`
  return {name:safeName,blob}
}
function csv(name,rows,keys,header=keys){
  const cell=v=>{
    let s=String(Array.isArray(v)?v.join('; '):v??'')
    if(/^\s*[=+@-]/.test(s))s="'"+s
    return /[",\r\n]/.test(s)?'"'+s.replaceAll('"','""')+'"':s
  }
  const data=[header.join(','),...rows.map(t=>keys.map(k=>cell(k==='timestamp'?t[k].slice(0,19).replace('T',' '):k==='sender_account_age_days'&&t[k]<0?'':t[k])).join(','))].join('\n')+'\n'
  return downloadBlob(name,new Blob([name==='results.csv'?'':'\ufeff',data],{type:'text/csv;charset=utf-8'}))
}
async function pdf(id){
  const a=byAcc.get(id)
  if(!a)throw new Error('Выберите счёт для отчёта.')
  const report=window.TracePDF.build({jsPDF:window.jspdf?.jsPDF,font:window.TraceFont,account:a,notes:note(id,await ask('advice',id)),sourceName:filename,graph:window.TraceGraph.build(neighbours(id),acc,{center:id,maxNodes:24})})
  if(report.bytes.byteLength<1000)throw new Error('PDF оказался пустым.')
  return downloadBlob('trace_lite_'+id+'.pdf',new Blob([report.bytes],{type:'application/pdf'}))
}

const fields=['transaction_id','timestamp','sender_account','receiver_account','amount']
document.addEventListener('click',e=>{
  const el=e.target.closest('[data-act]')
  if(!el)return
  const {act,id}=el.dataset
  if(act==='reviews'&&e.detail>1)return // второй щелчок двойного: кнопка только что сменилась
  switch(act){
    case 'close':modal.close();break
    case 'upload':upload();break
    case 'demo':demo();break
    case 'level':initialRisk=id;go('risks');break
    case 'kind':caseFilter={q:'',kind:id,order:'',shown:CASES_SHOWN};go('cases');break
    case 'story':showStory();break
    case 'example':sendQuestion(id);break
    case 'countArrivals':fillArrivals(true);break
    case 'answerCsv':csv('otvet_pomoshchnika.csv',answerRows.map(k=>byId.get(k)),[...fields,'channel','city','sender_account_age_days','risk_score','reasons']);break
    case 'account':account(id);break
    case 'tx':transaction(id);break
    case 'reset':delete tableState[current];go(current);break
    case 'prev':case 'next':gridPage+=act==='prev'?-1:1;renderRows();$('#grid').scrollIntoView();break
    case 'sort':reverse=order===id?!reverse:false;order=id;gridPage=0;renderRows();break
    case 'graphMode':graphMode=+id;groupIndex=0;graphStep=0;graphZoom=1;graph();break
    case 'showGraph':focus=id;graphMode=0;hops=1;graphZoom=1;go('graph');break
    case 'hop':hops=+id+1;graphZoom=1;graph();break
    case 'accountTab':accountTab=+id;account(activeAccount,true);break
    case 'question':question=id;for(const b of modal.querySelectorAll('[data-act=question]'))b.ariaPressed=String(b.dataset.id===id);showAnswer();break
    case 'moreCases':caseFilter.shown+=CASES_SHOWN;renderRows();break
    case 'case':go('cases',id);break
    case 'replay':replayCase(d.cases[id-1]);break
    case 'walletSample':openWallets();break
    case 'labelled':analyzeSample(LABELLED);break
    case 'pick':{
      const [column,...value]=id.split(':');$('#'+column).value=value.join(':');gridPage=0;renderRows();$('#register').scrollIntoView();break
    }
    case 'routeOpen':{const routes=[...d.chains,...d.cycles];routeIndex=routes.findIndex(r=>JSON.stringify(r)===id);if(routeIndex<0)routeIndex=0;graphMode=1;graphStep=0;graphZoom=1;go('graph');break}
    case 'graphStep':showStep(+id);break
    case 'zoomIn':graphZoom=Math.min(2.5,graphZoom+.25);setGraphZoom();bindGraphInteractions();break
    case 'zoomOut':graphZoom=Math.max(.75,graphZoom-.25);setGraphZoom();bindGraphInteractions();break
    case 'zoomReset':graphZoom=1;graphPanX=graphPanY=0;setGraphZoom();bindGraphInteractions();break
    case 'review':{
      const kind=id.split(':',1)[0],key=id.slice(kind.length+1)
      markForReview(kind,key)
      el.outerHTML=reviewBtn(kind,key);if(current==='export')exportsPage();break
    }
    case 'decide':{
      const [n,value]=id.split(':');decide(+n,value==='true');showVerdict(d.cases[n-1]);$(`[data-id="${id}"]`).focus();break
    }
    case 'reviews':go('export');break
    case 'remove':review.delete([...review.keys()][+id]);exportsPage();break
    case 'saveReview':csv('review_list.csv',[...review.values()],['kind','name','score','status','comment','at'],['тип','объект','риск','статус','комментарий','отмечено']);break
    case 'results':csv('results.csv',tx,['transaction_id','risk_score']);break
    case 'suspicious':csv('suspicious_transactions.csv',tx.filter(high).sort(ranked),[...fields,'risk_score','reasons']);break
    case 'accountCsv':csv('trace_lite_'+(id||focus)+'.csv',historyOf(id||focus),[...fields,'channel','city','sender_account_age_days','risk_score','level','reasons']);break
    case 'pdf':{
      const label=el.innerHTML;el.disabled=true;el.textContent='Готовим PDF'
      pdf(id||focus)
        .catch(err=>{console.error(err);popup('Ошибка отчёта','<p>'+esc(err.message||'Не удалось создать PDF. Обновите страницу и повторите.')+'</p>')})
        .finally(()=>{el.disabled=false;el.innerHTML=label})
      break
    }
    case 'downloadClose':$('#download-status').hidden=true;break
    case 'chartDay':chartPicked=chartPicked===id?'':id;plot();break
  }
})
document.addEventListener('keydown',e=>{if(['Enter',' '].includes(e.key)&&e.target.matches('g[data-act]')){e.preventDefault();e.target.dispatchEvent(new MouseEvent('click',{bubbles:true}))}})
bindHelper()
demo()
