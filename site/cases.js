'use strict'
// Раздел «Дела»: одна схема целиком. Что случилось, почему это важно, что проверить, где деньги.
// Здесь же «лента денег», ответы о счёте и список «похоже на тревогу, но не отмечено».
const REPLAY_AT_ONCE=2000 // на файлах побольше проигрывание запускается кнопкой, как в приложении
const REPLAY_MOVES=15 // длинное дело считается до минуты и держит поток Python: тоже по кнопке
const CASES_SHOWN=20
let caseFilter={q:'',kind:'',order:'',shown:CASES_SHOWN},question='money',motions=[]

const plural=(n,one,few,many)=>{
  n=Math.abs(Math.trunc(n))
  return n%10===1&&n%100!==11?one:n%10>=2&&n%10<=4&&(n%100<12||n%100>14)?few:many
}
const amountOf=(n,one,few,many)=>fmt(n)+' '+plural(n,one,few,many)
const operations=n=>amountOf(n,'операция','операции','операций')
const accountsWord=n=>amountOf(n,'счёт','счёта','счетов')
const transfers=n=>amountOf(n,'перевод','перевода','переводов')
const percent=v=>v==null?'нет данных':Math.round(v*100)+'%'
const shortDate=v=>date(v).slice(0,5)
const waiting=text=>`<p class="waiting" role="status"><i></i><span>${text}</span></p>`
const caseOf=test=>d.cases.find(test)
// Номера операций в квадратных скобках становятся ссылками, остальной текст остаётся текстом.
const withOperations=text=>String(text).split(/\[([^[\]]+)\]/).map((part,i)=>i%2?byId.has(part)?link('tx',part):esc('['+part+']'):esc(part)).join('')

// --- Анимации --------------------------------------------------------------------------------
// Рисуют те же модули, что и в приложении (ui/motion). Shadow DOM отделяет их стили от сайта.
// На телефоне лента не сжимается, а прокручивается вбок: иначе подписи не прочитать.
const MOTION_CSS=`:host{--st-font:"Source Sans 3",Arial,sans-serif}
@media(max-width:640px){.story{overflow-x:auto}.story .bar,.story .caption{position:sticky;left:0}
.story svg{width:660px}.story .id,.story .sum{font-size:23px}.story .small-text{font-size:22px}}`
const SWIPE='<p class="swipe">Рисунок шире экрана: листайте вбок.</p>'
const GRAPH_SWIPE=SWIPE.replace('swipe','swipe graph-swipe')
// На странице дела клавиши видеомонтажа работают, куда бы ни был направлен фокус.
document.addEventListener('keydown',e=>{if(current==='cases'&&!modal.open&&motions[0]?.key&&!e.target.closest('input,select,textarea,a,button,summary'))motions[0].key(e)})
const TABLE_SWIPE='<p class="swipe">Таблица шире экрана: листайте вбок. Вся строка открывается по нажатию.</p>'
const motionStyles={} // стиль анимации загружается один раз и дальше работает без сети
const motionStyle=name=>motionStyles[name]??=fetchFile('motion/'+name+'.css','text').catch(error=>{delete motionStyles[name];throw error})
async function showMotion(host,name,data,options={}){
  const code=import('./motion/'+name+'.js').catch(()=>{throw Error('Нет связи с сайтом: анимация не загрузилась. Проверьте интернет и обновите страницу.')})
  const [module,css]=await Promise.all([code,motionStyle(name)])
  if(!host.isConnected)return
  const shadow=host.shadowRoot||host.attachShadow({mode:'open'})
  shadow.innerHTML=`<style>${css}${MOTION_CSS}</style><div class="${name}"></div>`
  const motion=(name==='tape'?module.createTape:module.createStory)(shadow.lastElementChild,data,options)
  motions.push(motion)
  // На телефоне рисунок шире экрана и целиком не виден: сам он показ не начнёт.
  if(name==='tape'&&!options.manual&&matchMedia('(max-width:640px) and (prefers-reduced-motion:no-preference)').matches){
    const seen=new IntersectionObserver(([box])=>{if(box.isIntersecting){seen.disconnect();if(motions.includes(motion))motion.play()}},{threshold:.5})
    seen.observe(host)
  }
  return motion
}
function showStory(){
  popup('Как это работает','<div id="story"></div>'+SWIPE)
  modal.classList.add('wide')
  const host=$('#story')
  showMotion(host,'story',content.story).catch(error=>{host.innerHTML=`<p class="notice warning">${esc(error.message)}</p>`})
}
function stopMotions(){for(const motion of motions)motion.destroy();motions=[]}

// --- Решения аналитика -----------------------------------------------------------------------
// Решение хранится как статус дела в списке проверки, поэтому попадает и в его выгрузку.
const verdictOf=n=>({[CONFIRMED]:true,[ORDINARY]:false})[review.get('дело'+n)?.status]
const decisions=()=>new Map([...review.values()].filter(v=>v.kind==='дело').map(v=>[+v.id,verdictOf(v.id)]).filter(([,v])=>v!==undefined))
const verdictMark=n=>{const v=verdictOf(n);return v===undefined?'':`<span class="verdict ${v?'is-real':''}">${v?'подтвердилось':'обычный перевод'}</span>`}
function decide(n,confirmed){
  const key='дело'+n,old=review.get(key)
  if(verdictOf(n)===confirmed)old.status=statuses[0]
  else{ // решённое последним стоит в списке последним: по этому порядку считаются совпадения
    markForReview('дело',n);const row=review.get(key)
    row.status=confirmed?CONFIRMED:ORDINARY;review.delete(key);review.set(key,row)
  }
}
function verdictBox(c){
  const done=decisions(),mine=done.get(c.number),h=TraceLearning.hint(d,c,done)
  const [next,order]=TraceLearning.advice(d,done),[hits,total]=TraceLearning.agreement(d,done)
  const choice=(value,label)=>`<button data-act="decide" data-id="${c.number}:${value}" aria-pressed="${mine===value}">${label}</button>`
  return `<h3>Ваше решение</h3><div class="verdict-buttons">${choice(true,'Подтвердилось')}${choice(false,'Обычный перевод')}</div>
    ${mine===undefined?`<p>${h.text?`${esc(h.text)} По вашим решениям ${h.chance>=.5?'скорее подтвердится':'скорее обычный перевод'}.`:'Отметьте итог проверки, и порядок остальных дел подстроится под ваши решения.'}</p>`
      :`<p>${esc(next)}</p>${order.length?`<a class="button primary" href="#cases/${order[0]}">Открыть дело ${order[0]}</a>`:''}`}
    ${total?`<p class="muted">Подсказка совпала с вашим решением: ${hits} из ${total}.</p>`:''}`
}
// Страница дела уже открыта: меняются только отметки, показ ленты не начинается заново.
function showVerdict(c){
  $('#verdict').innerHTML=verdictBox(c)
  $('#case-review').innerHTML=reviewBtn('дело',c.number)
  $('.bin-item.is-current .verdict')?.remove();$('.bin-item.is-current>span').insertAdjacentHTML('beforeend',verdictMark(c.number))
}

// --- Список дел ------------------------------------------------------------------------------
function caseRow(c,note=''){
  const start=c.route||'Начать со счёта '+c.start_account
  return `<a class="case-row" href="#cases/${c.number}"><span class="case-scheme">${content.schemes[c.kind]}</span>
    <span class="case-text"><b>${c.number}. ${esc(c.summary)}</b><small>${esc(c.title)}. ${esc(start)}</small>${note?`<small class="case-note">${esc(note)}</small>`:''}${verdictMark(c.number)}</span>
    <span class="case-facts"><b>${money(c.amount)}</b><span>${operations(c.tids.length)}, ${shortDate(c.start)}</span></span>${badge(c.score)}</a>`
}
// Разобранные дела уходят в конец, остальные стоят по вашим решениям.
function caseOrder(){
  const done=decisions(),left=TraceLearning.queue(d,done)
  return [...left.map(([c,h])=>[c,h.text]),...d.cases.filter(c=>done.has(c.number)).map(c=>[c,''])]
}
const caseQueue=()=>d.cases.length?`<div class="case-list">${caseOrder().slice(0,7).map(([c,note])=>caseRow(c,note)).join('')}</div>`:empty('Дел нет','Операций высокого риска нет, отдельные дела не открыты.')
function casesPage(number){
  if(number)return casePage(caseOf(c=>c.number===+number))
  const total=count(d.cases),links=d.cases.filter(c=>c.tids.length>1).length
  const kinds=unique(d.cases.map(c=>c.kind))
  page.innerHTML=`<section class="section-stats">${stat('Дел для проверки',fmt(d.cases.length),'Одна схема в каждом')}${stat('Денег в делах',money(total),'Пересылки не считаются дважды')}${stat('Схем из нескольких переводов',fmt(links),'Остальные из одного перевода')}</section>
    <section class="register"><div class="filter-bar"><label class="search-field"><span>Поиск</span><input type="search" id="q" placeholder="Номер счёта или операции" value="${esc(caseFilter.q)}"></label>
    <label>Вид схемы<select id="kind">${option('','Все виды')}${kinds.map(k=>option(k,content.kinds[k])).join('')}</select></label>
    <label>Порядок<select id="order">${option('score','По оценке')}${option('mine','По вашим решениям')}</select></label></div><div id="grid"></div></section>`
  $('#kind').value=kinds.includes(caseFilter.kind)?caseFilter.kind:''
  const orderNow=()=>caseFilter.order||(decisions().size?'mine':'score')
  $('#order').value=orderNow()
  const show=()=>{
    const mine=orderNow()==='mine',solved=decisions().size,sorted=mine?caseOrder():d.cases.map(c=>[c,''])
    const q=caseFilter.q.trim().toLowerCase()
    const found=sorted.filter(([c])=>(!caseFilter.kind||c.kind===caseFilter.kind)&&(!q||[...c.accounts,...c.tids].some(x=>x.toLowerCase().includes(q))))
    $('#grid').innerHTML=`<div class="register-count"><span>Найдено дел <b>${found.length}</b></span><span>${money(count(found.map(([c])=>c)))}</span></div>
      ${mine&&d.cases.length?`<p class="register-note">${solved?`Разобрано дел: ${solved} из ${d.cases.length}. Похожие на подтверждённые стоят выше, похожие на обычные ниже. Оценки не меняются.`:'Решений пока нет. Откройте дело и отметьте, подтвердилось ли подозрение: порядок начнёт подстраиваться.'}</p>`:''}
      ${found.length?`<div class="case-list">${found.slice(0,caseFilter.shown).map(([c,note])=>caseRow(c,note)).join('')}</div>`:d.cases.length?empty('Ничего не найдено','Измените поиск или вид схемы.'):empty('Дел нет','Операций высокого риска в этом файле не найдено.')}
      ${found.length>caseFilter.shown?`<div class="pager"><small>${caseFilter.shown} из ${found.length}</small>${btn('moreCases','Показать ещё')}</div>`:''}`
  }
  renderRows=show
  $('#q').oninput=e=>{caseFilter={...caseFilter,q:e.target.value,shown:CASES_SHOWN};show()}
  $('#kind').onchange=e=>{caseFilter={...caseFilter,kind:e.target.value,shown:CASES_SHOWN};show()}
  $('#order').onchange=e=>{caseFilter={...caseFilter,order:e.target.value,shown:CASES_SHOWN};show()}
  show()
}

// --- Одно дело -------------------------------------------------------------------------------
function casePage(c){
  if(!c)return go('cases')
  const step=(other,label,way)=>other?`<a class="button" href="#cases/${other.number}" title="${label}" aria-label="${label}">${icon(way)}</a>`:''
  page.innerHTML=`<div class="desk">
  <aside class="bin" aria-label="Все дела"><div class="bin-head"><h3>Дела</h3><a class="text-link" href="#cases">Списком <span>${d.cases.length}</span></a></div>
    ${d.cases.map(x=>`<a class="bin-item ${x===c?'is-current':''}" ${x===c?'aria-current="true"':''} href="#cases/${x.number}"><span><b>${x.number}. ${esc(x.title)}</b><small>${money(x.amount)}, ${shortDate(x.start)}</small>${verdictMark(x.number)}</span>${badge(x.score)}</a>`).join('')}</aside>
  <div class="desk-main">
    <div class="desk-head"><div><h2>${esc(c.summary)}</h2><p>Дело ${c.number}, ${esc(c.title[0].toLowerCase()+c.title.slice(1))}. ${time(c.start)}${c.span?', длилось '+c.span:''}. ${operations(c.tids.length)}, ${accountsWord(c.accounts.length)}.</p></div>
      <div class="row"><a class="button bin-nav" href="#cases" aria-label="Все дела">${icon('cases')}</a>${step(d.cases[c.number-2],'Предыдущее дело','prev')}${step(d.cases[c.number],'Следующее дело','next')}</div></div>
    <div id="tape">${waiting('Собираем переводы дела')}</div>
    <div id="alarm"></div><p class="tape-note"></p>
    <div id="wallets">${walletNote(c.accounts)}</div>
    <section class="register" id="money">${detailHead('Где деньги сейчас')}${waiting('Следим за деньгами по следующим переводам')}</section>
    <section class="register">${detailHead(`Операции дела, ${c.tids.length}`)}${table(c.tids.slice(0,200).map(k=>byId.get(k)),csvCols)}${c.tids.length>200?`<p class="register-note">Показаны первые 200 операций из ${fmt(c.tids.length)}.</p>`:''}</section>
  </div>
  <aside class="inspector" aria-label="Свойства дела">
    <section class="s-${level(c.score)}"><div class="score-line"><strong>${c.score}</strong><p><b>${levels[level(c.score)]} риск</b><br>оценка дела из 100</p></div><div class="meter"><i style="width:${c.score}%"></i></div><div id="case-review">${reviewBtn('дело',c.number)}</div></section>
    <section id="verdict">${verdictBox(c)}</section>
    <section><h3>Почему обратить внимание</h3>${list(c.why)}</section>
    <section><h3>Что проверить</h3><p>${esc(c.check)}</p><div class="row">${btn('account','Счёт '+esc(c.start_account),c.start_account)}${btn('showGraph','На графе',c.start_account)}</div></section>
    <section><h3>Возможное обычное объяснение</h3><p>${esc(c.innocent[0].toUpperCase()+c.innocent.slice(1))}.</p></section>
    <section id="expect"><h3>Прогноз</h3>${waiting('Сравниваем с другими делами')}</section>
  </aside></div>`
  const bin=$('.bin'),mark=$('.bin-item.is-current');bin.scrollTop=mark.offsetTop-bin.clientHeight/2
  fillCase(c)
}
async function fillCase(c){
  const host=$('#tape'),where=$('#money'),progress=text=>{if(host.isConnected)host.innerHTML=waiting(text)}
  let view
  try{view=await ask('case',c.number,progress)}
  catch(error){
    if(host.isConnected)host.innerHTML=where.innerHTML=$('#expect').innerHTML=`<p class="notice warning">${esc(error.message)}</p>`
    return
  }
  if(!host.isConnected)return
  where.innerHTML=moneyNow(view)
  $('#expect').innerHTML=expectation(view.forecast)
  // Дальше только рисунок: если он не загрузился, посчитанный путь денег остаётся на странице.
  try{
    host.innerHTML=''
    const replay=view.moves>1
    // Для демо-файла ответ готов заранее: лента сразу рисуется с чертой первого сигнала.
    const known=replay&&engine.file.demo?await ask('alarm',c.number):null
    const tape=await drawTape(host,view,known)
    if(!tape)return
    tapeNote(view,known)
    if(known)return showAlarm(known)
    if(!replay)return
    if(engine.file.demo||tx.length<=REPLAY_AT_ONCE&&view.moves<=REPLAY_MOVES)replayCase(c)
    else $('#alarm').innerHTML=btn('replay',icon('flag')+'Когда сработал бы сигнал?',c.number)+'<p class="muted">Файл проиграется заново. На длинном деле это может занять минуту и больше.</p>'
  }catch(error){
    if(host.isConnected)host.innerHTML=`<p class="notice warning">${esc(error.message)}</p>`
  }
}
const drawTape=(host,view,alarm,options)=>showMotion(host,'tape',alarm?.flag?{...view.tape,alarm:alarm.flag}:view.tape,{onAccount:id=>account(id),...options})
function tapeNote(view,alarm){
  $('.tape-note').textContent='Полоса: деньги лежат на счёте. Лента: переходят на другой счёт. Чем толще, тем больше сумма, цвет зависит от роли счёта. Долгие паузы сжаты. Синий курсор можно тянуть, пробел запускает показ, J и L листают переводы.'
    +(view.cut?' '+view.cut:'')
    +(alarm?' Чтобы найти первый сигнал, файл проигран заново: на каждом шаге оценки считались только по операциям, которые уже случились.':'')
}
const showAlarm=alarm=>{$('#alarm').innerHTML=`<p class="alarm-note">${icon('flag')}<span><b>Если бы смотрели вживую.</b> ${esc(alarm.text)}</span></p>`}
async function replayCase(c){
  const place=$('#alarm'),host=$('#tape')
  place.innerHTML=waiting('Проигрываем файл заново, операция за операцией: на каком переводе появился бы сигнал')
  try{
    const view=await ask('case',c.number),alarm=await ask('alarm',c.number)
    if(!place.isConnected)return
    if(!alarm){place.innerHTML='';return}
    showAlarm(alarm);tapeNote(view,alarm)
    // Черта сигнала добавляется, не сбивая уже идущий показ.
    const {position:at,playing}=motions[0]||{position:0}
    stopMotions()
    const tape=await drawTape(host,view,alarm,{manual:at>0})
    if(tape&&at>0){tape.seek(at);if(playing)tape.play()}
  }catch(error){if(place.isConnected)place.innerHTML=`<p class="notice warning">${esc(error.message)}</p>`}
}
function moneyNow(view){
  return `${detailHead('Где деньги сейчас')}<p>В схему вошло <b>${money(view.start)}</b>. Лента выше кончается последним переводом дела, а здесь учтены и следующие траты. Вот где эти деньги по оценке к ${shortDate(view.until)} ${view.until.slice(11,16)}:</p>
  <div class="scroll"><table><thead><tr><th>Счёт</th><th class="num">Сколько там</th><th>Доля</th><th>Риск счёта</th><th>Роль</th></tr></thead><tbody>${view.holders.map(h=>`<tr data-act="account" data-id="${esc(h.account)}"><td>${link('account',h.account)}</td><td class="num">${money(Math.round(h.amount))}</td><td><span class="share"><i style="width:${Math.min(100,h.share*100)}%"></i></span>${percent(h.share)}</td><td>${badge(h.risk)}</td><td>${esc(h.role)}</td></tr>`).join('')}</tbody></table></div>
  <div class="register-note">${view.rest>=1?`<p>Ещё ${money(Math.round(view.rest))} (${percent(view.rest/view.start)}) разошлись мелкими тратами: меньше 1% на каждом счёте.</p>`:''}<p>Цифры примерные, остатков на счетах в файле нет. Считаем, что пришедшие деньги тратятся первыми, и смотрим не дальше 72 часов.</p></div>
  ${view.later.length?`<details class="later"><summary>Куда тратили дальше: ${transfers(view.later.length)}</summary><div class="scroll"><table><thead><tr><th>Операция</th><th>Время</th><th>Откуда</th><th>Куда</th><th class="num">Из отслеживаемых</th></tr></thead><tbody>${view.later.map(f=>`<tr><td>${link('tx',f.tid)}</td><td>${time(f.time)}</td><td>${link('account',f.sender)}</td><td>${link('account',f.receiver)}</td><td class="num">${money(Math.round(f.amount))}</td></tr>`).join('')}</tbody></table></div></details>`:''}`
}

// --- Вопросы о счёте -------------------------------------------------------------------------
const questionsTab=()=>`<div class="questions" role="group" aria-label="Вопрос о счёте">${Object.entries(d.questions).map(([key,text])=>`<button data-act="question" data-id="${key}" aria-pressed="${key===question}">${esc(text)}</button>`).join('')}</div>
  <div id="answer" aria-live="polite">${waiting('Собираем ответ')}</div><p class="detail-footnote">Ответы собраны из результатов анализа на этом устройстве, без интернета и без языковой модели. Номера операций можно открыть.</p>`
const checkList=items=>`<ul class="check-list">${items.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`
async function showAdvice(id){
  const place=$('#checks'),box=$('#excuses')
  try{
    const {checks,excuses}=await ask('advice',id)
    if(!place.isConnected)return
    place.innerHTML=checks.length?checkList(checks):'<p class="muted">Проверка по обнаруженным признакам не требуется.</p>'
    if(excuses.length){box.hidden=false;box.innerHTML=detailHead('Возможные обычные объяснения')+list(excuses)}
  }catch(error){if(place.isConnected)place.innerHTML=`<p class="notice warning">${esc(error.message)}</p>`}
}
async function showAnswer(){
  const host=$('#answer')
  if(!host)return
  try{
    const lines=(await ask('answers',activeAccount,text=>{if(host.isConnected)host.innerHTML=waiting(text)}))[question]
    if(host.isConnected)host.innerHTML=`<ul>${lines.map(line=>`<li>${withOperations(line)}</li>`).join('')}</ul>`
  }catch(error){if(host.isConnected)host.innerHTML=`<p class="notice warning">${esc(error.message)}</p>`}
}

// --- Похоже на тревогу, но не отмечено -------------------------------------------------------
const GROUP_ROWS=50
const clearedSection=()=>d.cleared.length?`<section class="cleared"><div class="heading"><div><h2>Похоже на тревогу, но не отмечено</h2><p class="subheading">Простое правило приняло бы эти операции за подозрительные. Система их узнала и не подняла в высокий риск.</p></div></div>
  ${d.cleared.map((g,i)=>`<details data-group="${i}"><summary><b>${esc(g.title)}</b><span>${esc(g.found)}</span><p>${esc(g.why)}</p></summary><div></div></details>`).join('')}</section>`:''
function bindCleared(){
  for(const box of page.querySelectorAll('[data-group]'))box.ontoggle=()=>{
    const {tids}=d.cleared[+box.dataset.group],place=box.lastElementChild
    if(box.open&&!place.innerHTML)place.innerHTML=table(tids.slice(0,GROUP_ROWS).map(k=>byId.get(k)),{...txCols,reasons:'Причины'})
      +(tids.length>GROUP_ROWS?`<p class="register-note">Показаны ${GROUP_ROWS} самых крупных операций из ${fmt(tids.length)}.</p>`:'')
  }
}
