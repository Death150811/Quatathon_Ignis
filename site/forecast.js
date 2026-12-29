'use strict'
// Раздел «Прогноз»: сколько времени у аналитика. Числа считает trace_lite/forecast.py, здесь показ.
let arrived=null,reaction=30 // приходы денег на последний счёт дел; минуты до звонка на ползунке

const mins=m=>m<90?`${Math.round(m)} мин`:m<2880?`${fmt(+(m/60).toFixed(1))} ч`:amountOf(Math.round(m/1440),'день','дня','дней')
const stillThere=(steps,minute)=>steps.findLast(([at])=>at<=minute)[1]

// Кривая: какая доля крупных сумм ещё лежит на счёте через столько минут после прихода.
const LIMIT=180
function curveChart(f,width,height,dark=false){
  const left=40,right=dark?22:150,bottom=26,w=width-left-right,h=height-bottom-10,x=m=>left+m/LIMIT*w,y=v=>10+(1-v)*h
  const path=steps=>{
    let d=`M${x(0)},${y(1)}`
    for(const [at,share] of steps)if(at&&at<=LIMIT)d+=`H${x(at)}V${y(share)}`
    return d+`H${x(LIMIT)}`
  }
  const risky=f.curves.high,other=f.curves.other
  const name=(curve,text,color)=>{const v=stillThere(curve.steps,LIMIT);return dark?'':`<text class="strong" x="${x(LIMIT)+10}" y="${y(v)+1}">${text}</text><text x="${x(LIMIT)+10}" y="${y(v)+17}">${percent(v)} через 3 часа</text>`}
  return `<svg class="chart curve" viewBox="0 0 ${width} ${height}" role="img" aria-label="Через час на счёте остаётся ${percent(stillThere(risky.steps,60))} крупных подозрительных сумм и ${percent(stillThere(other.steps,60))} обычных">
    ${[0,.5,1].map(v=>`<path class="${v?'grid':'axis'}" d="M${left} ${y(v)}H${x(LIMIT)}"/><text x="${left-8}" y="${y(v)+4}" text-anchor="end">${v*100}%</text>`).join('')}
    ${[0,30,60,90,120,150,180].filter(m=>!dark||m%60===0).map(m=>`<text x="${x(m)}" y="${height-6}" text-anchor="middle">${m?m+' мин':'пришли'}</text>`).join('')}
    <path d="${path(risky.steps)}V${y(0)}H${x(0)}Z" fill="var(--high)" fill-opacity=".1"/>
    <path d="${path(other.steps)}" fill="none" stroke="var(--other)" stroke-width="2"/><path d="${path(risky.steps)}" fill="none" stroke="var(--high)" stroke-width="2"/>
    ${name(other,'Обычные')}${name(risky,'Подозрительные')}</svg>`
}
async function fillUrgent(){
  const host=$('#urgent')
  try{
    const f=await ask('forecast')
    if(!host.isConnected)return
    const risky=f.curves.high
    host.innerHTML=risky.sums<10?`<p>В файле мало крупных подозрительных сумм (${risky.sums}), прогноз по ним не строим.</p><a class="button" href="#forecast">Подробнее</a>`:
      `<strong>${percent(1-stillThere(risky.steps,30))} за 30 минут</strong><p>Такая доля крупных подозрительных сумм уходит со счёта за полчаса. Обычные крупные суммы остаются: ${percent(stillThere(f.curves.other.steps,30))} на месте.</p>${curveChart(f,340,150,true)}<a class="button primary" href="#forecast">Что можно успеть</a>`
  }catch(error){if(host.isConnected)host.innerHTML=`<p>${esc(error.message)}</p>`}
}

// Остановка денег на шкале времени: полоса: где ждали 8 из 10, риска: обычно, точки: как было.
const WAIT_MARKS=[[10,'10 мин'],[30,'30'],[60,'1 ч'],[240,'4 ч'],[720,'12 ч']]
const waitX=(minute,width)=>8+(Math.log(Math.max(5,Math.min(1000,minute)))-Math.log(5))/Math.log(200)*(width-16)
const waitAxis=width=>`<svg class="chart" viewBox="0 0 ${width} 16" style="width:100%" role="img" aria-label="Сколько деньги ждали на счёте: от 5 минут до 16 часов">${WAIT_MARKS.map(([m,text])=>`<text x="${waitX(m,width)}" y="12" text-anchor="middle">${text}</text>`).join('')}</svg>`
function waitScale(move,width=300,labels=true){
  const x=m=>waitX(m,width)
  return `<svg class="chart" viewBox="0 ${labels?0:10} ${width} ${labels?46:28}" role="img" aria-label="Обычно ${mins(move.typical)}, восемь из десяти от ${mins(move.soonest)} до ${mins(move.latest)}">
    <path class="axis" d="M8 24H${width-8}"/>${WAIT_MARKS.map(([m,text])=>`<path class="axis" d="M${x(m)} 21v6"/>${labels?`<text x="${x(m)}" y="43" text-anchor="middle">${text}</text>`:''}`).join('')}
    <rect x="${x(move.soonest)}" y="17" width="${x(move.latest)-x(move.soonest)}" height="14" fill="var(--middle)" fill-opacity=".28"/><path d="M${x(move.typical)} 13v22" stroke="var(--middle)" stroke-width="3"/>
    ${move.actual.map(m=>`<circle cx="${x(m)}" cy="24" r="4.5" fill="${m>=move.soonest&&m<=move.latest?'var(--sink)':'var(--high)'}" stroke="var(--panel)" stroke-width="1.5"><title>${mins(m)}</title></circle>`).join('')}</svg>`
}
const scaleLegend=()=>`<div class="legend"><span>${dot('var(--middle)')}Прогноз по другим делам</span><span>${dot('var(--sink)')}Как было, попали</span><span>${dot('var(--high)')}Как было, мимо</span></div>`
const expectation=move=>`<h3>Прогноз</h3>${move?`<p>Следующий перевод обычно уходит через <b>${mins(move.typical)}</b>, в восьми случаях из десяти от ${mins(move.soonest)} до ${mins(move.latest)}.</p>${waitScale(move)}
  <p class="register-note">Точками показано, как было в этом деле: ${move.actual.map(mins).join(', ')}. Прогноз построен по ${amountOf(move.seen,'остановке','остановкам','остановкам')} денег в других делах, это дело он не видел.</p><p style="margin-top:8px"><a href="#forecast">Насколько он точен</a></p>`:
  '<p class="muted">В этом деле деньги не пересылались дальше, или в файле мало похожих случаев. Прогноз не строим.</p>'}`

function reactionResult(){
  const total=count(arrived),ahead=arrived.filter(a=>a.minutes>reaction),saved=count(ahead),all=new Set(arrived.map(a=>a.case)).size
  const [unit,short]=total>=1e6?['млн ',v=>fmt(+(v/1e6).toFixed(1))]:['',fmt]
  $('#reaction-out').textContent=mins(reaction)
  $('#saved').innerHTML=`<strong>${short(saved)} из ${short(total)} ${unit}₸</strong><p>ещё не дошли бы до последнего счёта. Это ${amountOf(new Set(ahead.map(a=>a.case)).size,'дело','дела','дел')} из ${all}.</p>`
  $('#saved-fill').style.width=saved/total*100+'%'
  const line=$('#reaction-line'),x=reactionX(reaction);line.setAttribute('d',`M${x} 0V${line.dataset.h}`)
  for(const dot of page.querySelectorAll('[data-minutes]'))dot.setAttribute('fill',+dot.dataset.minutes>reaction?'var(--high)':'var(--low)')
}
// На телефоне название дела стоит над своей строкой, а не слева от неё.
let plotBox={width:760,left:250,row:24}
const reactionX=m=>plotBox.left+Math.log1p(Math.max(0,Math.min(1440,m)))/Math.log1p(1440)*(plotBox.width-plotBox.left-20)
function arrivalChart(){
  const cases=unique(arrived.map(a=>a.case)).map(n=>caseOf(c=>c.number===n)),{width,left,row}=plotBox,above=row>30,h=cases.length*row,most=Math.max(...arrived.map(a=>a.amount))
  return `<svg class="chart" viewBox="0 0 ${width} ${h+28}" role="img" aria-label="Когда деньги дошли до последнего счёта в каждом деле">
    ${(above?[0,5,30,180]:[0,5,15,30,60,180,720]).map(m=>`<path class="grid" d="M${reactionX(m)} 0V${h}"/><text x="${reactionX(m)}" y="${h+20}" text-anchor="middle">${m?mins(m):'сигнал'}</text>`).join('')}
    <path id="reaction-line" data-h="${h}" stroke="var(--accent)" stroke-width="2.5"/>
    ${cases.map((c,i)=>{const y=i*row+(above?row-12:row/2);return `<text class="link" x="0" y="${above?y-14:y+5}" data-act="case" data-id="${c.number}">${c.number}. ${esc(c.title)}</text><path class="grid" d="M${left} ${y}H${width-20}"/>
      ${arrived.filter(a=>a.case===c.number).map(a=>`<circle data-minutes="${a.minutes}" cx="${reactionX(a.minutes)}" cy="${y}" r="${4+7*Math.sqrt(a.amount/most)}" stroke="var(--panel)" stroke-width="1.5"><title>${money(a.amount)}: ${a.minutes>0?`через ${mins(a.minutes)} после сигнала`:'до сигнала или вместе с ним'}</title></circle>`).join('')}`}).join('')}
    </svg>`
}
function showArrivals(){
  const host=$('#reaction')
  if(!arrived.length){host.innerHTML='<p class="muted">В файле нет дел из нескольких переводов, считать нечего.</p>';return}
  plotBox=page.clientWidth<560?{width:340,left:22,row:44}:{width:760,left:250,row:24}
  host.innerHTML=`<div class="reaction"><div><label>Позвонить через<output id="reaction-out"></output><input type="range" id="reaction-range" min="0" max="180" step="5" value="${reaction}" aria-label="Минут от первого сигнала до звонка"></label>
    <div class="saved" id="saved" aria-live="polite"></div><div class="fill"><i id="saved-fill"></i></div><p class="register-note">Время идёт от первого сигнала, когда система впервые дала бы 70 и выше, видя только прошлые переводы.</p></div>
    <div class="scroll">${arrivalChart()}<p class="register-note">Точка это перевод на последний счёт дела, размер зависит от суммы. Синяя черта показывает ваш звонок: красные точки правее неё ещё не случились. Нажмите на дело, чтобы открыть его.</p></div></div>`
  $('#reaction-range').oninput=e=>{reaction=+e.target.value;reactionResult()}
  reactionResult()
}
async function fillArrivals(force=false){
  const host=$('#reaction'),cases=d.cases.filter(c=>c.tids.length>1)
  if(arrived)return showArrivals()
  if(!engine.file.demo&&!force&&cases.length){
    host.innerHTML=`<p>Чтобы узнать, когда появился бы первый сигнал, файл проигрывается заново для каждого дела. Это может занять несколько минут.</p><div class="row" style="margin-top:10px">${btn('countArrivals','Посчитать по '+amountOf(cases.length,'делу','делам','делам'),'','primary')}</div>`
    return
  }
  const file=engine.file,found=[]
  try{
    for(const [i,c] of cases.entries()){
      if(host.isConnected&&!file.demo)host.innerHTML=waiting(`Проигрываем файл заново: дело ${i+1} из ${cases.length}`)
      found.push(...await ask('arrival',c.number))
      if(file!==engine.file||!host.isConnected)return
    }
    arrived=found;showArrivals()
  }catch(error){if(host.isConnected)host.innerHTML=`<p class="notice warning">${esc(error.message)}</p>`}
}
async function forecastPage(){
  page.innerHTML=`<section class="panel"><h2>Что можно успеть после первого сигнала</h2><p class="subheading" style="margin-bottom:16px">Сдвиньте ползунок: через сколько минут аналитик свяжется с клиентом.</p><div id="reaction">${waiting('Считаем')}</div></section>
    <div id="curves">${waiting('Считаем, сколько деньги лежат на счетах')}</div>`
  fillArrivals()
  const host=$('#curves'),narrow=page.clientWidth<560
  try{
    const f=await ask('forecast')
    if(!host.isConnected)return
    const risky=f.curves.high,other=f.curves.other,at=(m,c)=>percent(stillThere(c.steps,m))
    host.innerHTML=`<section class="panel"><div class="heading"><div><h2>Как быстро уходят крупные суммы</h2><p class="subheading">Доля сумм от ${money(Math.round(f.large))}, которые ещё лежат на счёте получателя</p></div></div>${risky.sums?curveChart(f,narrow?340:900,narrow?210:270,narrow)+(narrow?`<div class="legend"><span>${dot('var(--high)')}Подозрительные</span><span>${dot('var(--other)')}Обычные</span></div>`:''):'<p class="muted">Крупных подозрительных сумм в файле нет.</p>'}
      <div class="two" style="margin-top:18px"><div class="scroll"><table><thead><tr><th>Прошло времени</th>${[15,30,60,120,1440].map(m=>`<th class="num">${mins(m)}</th>`).join('')}</tr></thead><tbody>
        <tr><td>Подозрительные, ${risky.sums}</td>${[15,30,60,120,1440].map(m=>`<td class="num">${at(m,risky)}</td>`).join('')}</tr><tr><td>Обычные, ${other.sums}</td>${[15,30,60,120,1440].map(m=>`<td class="num">${at(m,other)}</td>`).join('')}</tr></tbody></table></div>
        <p class="muted">Деньги считаются ушедшими, когда со счёта отправили половину пришедшей суммы. Следим не дольше 72 часов.</p></div></section>
      ${f.moves.length?`<section class="panel"><div class="heading"><div><h2>Прогноз следующего перевода: ${f.hits} из ${f.stops} попали</h2><p class="subheading">Каждое дело предсказано так, будто его в файле нет. По расчёту в прогноз должно попадать около 8 из 10.</p></div>${scaleLegend()}</div>
        <div class="scroll"><table class="waits"><thead><tr><th>Дело</th><th>${waitAxis(narrow?300:460)}</th><th>Прогноз</th><th class="num">Попали</th></tr></thead><tbody>${f.moves.map(m=>`<tr><td>${btn('case',`${m.case}. ${esc(m.title)}`,m.case,'link')}</td><td style="width:46%;min-width:300px">${waitScale(m,narrow?300:460,false)}</td><td>${mins(m.typical)}, от ${mins(m.soonest)} до ${mins(m.latest)}</td><td class="num">${m.hits} из ${m.actual.length}</td></tr>`).join('')}</tbody></table></div></section>`:''}
      <section class="panel prose"><h2>Чего этот прогноз не знает</h2><ul><li>Быстрая пересылка сама повышает оценку, поэтому среди подозрительных сумм быстрых больше, чем было бы при случайном отборе.</li><li>Остатков на счетах в файле нет. Считаем, что первыми тратятся пришедшие деньги.</li><li>Случаев мало: ${amountOf(risky.sums,'крупная подозрительная сумма','крупные подозрительные суммы','крупных подозрительных сумм')} и ${amountOf(f.stops,'остановка','остановки','остановок')} денег в делах. На другом файле числа изменятся, и страница посчитает их заново.</li><li>Прогноз подсказывает, кому звонить раньше. Система не блокирует деньги и не советует это делать автоматически.</li></ul></section>`
  }catch(error){if(host.isConnected)host.innerHTML=`<p class="notice warning">${esc(error.message)}</p>`}
}
