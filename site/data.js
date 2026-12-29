'use strict'
// Раздел «Данные»: все колонки CSV в числах и сводках. Считает trace_lite.summary, здесь только показ.
const channelName=v=>d.channels[v]||v||d.unknown
const cityName=v=>v||d.unknown
const fullTime=v=>date(v)+' '+v.slice(11,19)
const ageText=days=>days<0?d.unknown:days<365?amountOf(days,'день','дня','дней'):amountOf(Math.trunc(days/365),'год','года','лет')
// Колонка CSV: русское название и имя в файле.
const csvNames={transaction_id:'Операция',timestamp:'Дата и время',sender_account:'Отправитель',receiver_account:'Получатель',amount:'Сумма, ₸',channel:'Канал',city:'Город',sender_account_age_days:'Возраст счёта, дн.'}
const csvCols={...csvNames,risk_score:'Риск',reasons:'Главная причина'}
const CITIES_SHOWN=12

function factsSection(){
  const f=d.facts,card=(title,value)=>`<div class="fact"><span>${title}</span><b>${value}</b></div>`
  return `<section class="facts">${card('Операций',fmt(f.operations))}${card('Уникальных счетов',fmt(f.accounts))}${card('Отправителей',fmt(f.senders))}${card('Получателей',fmt(f.receivers))}${card('Общая сумма',money(f.total))}${card('Средняя сумма',money(Math.round(f.mean)))}${card('Медианная сумма',money(Math.round(f.median)))}${card('Операций 70+',fmt(f.high))}
    <p>Период: ${time(f.start)} – ${time(f.end)}. Некорректных строк: ${fmt(d.skipped.length)}.</p></section>`
}
function breakdown(title,column,rows,filter=''){
  const most=Math.max(...rows.map(r=>r.operations),1),shown=rows.slice(0,CITIES_SHOWN)
  return `<div class="breakdown"><h3>${title} <code>${column}</code></h3><table><thead><tr><th>Значение</th><th>Операций</th><th class="num">Сумма</th><th class="num">70+</th></tr></thead><tbody>
    ${shown.map(r=>`<tr><td>${filter?btn('pick',esc(r.name),filter+':'+r.name,'link'):esc(r.name)}</td><td><span class="share"><i style="width:${r.operations/most*100}%"></i><i class="high" style="width:${r.high/most*100}%"></i></span>${fmt(r.operations)}</td><td class="num">${money(Math.round(r.amount))}</td><td class="num">${fmt(r.high)}</td></tr>`).join('')}
    </tbody></table>${rows.length>shown.length?`<p class="muted">Показаны ${shown.length} из ${rows.length}, остальные — в фильтре.</p>`:''}</div>`
}
function hourChart(rows){
  const most=Math.max(...rows.map(r=>r.operations),1)
  return `<div class="breakdown"><h3>Час операции <code>timestamp</code></h3><div class="hours" role="img" aria-label="${rows.filter(r=>r.operations).map(r=>`${r.name}:00 — ${r.operations}`).join(', ')}">${rows.map(r=>`<span title="${r.name}:00–${r.name}:59 · ${operations(r.operations)} · ${money(Math.round(r.amount))} · высокий риск: ${r.high}"><b style="height:${r.operations/most*100}%"><i style="height:${r.operations?r.high/r.operations*100:0}%"></i></b><small>${r.name%6===0||r.name===23?r.name:''}</small></span>`).join('')}</div>
    <p class="muted">С полуночи до 6 утра: ${operations(rows.slice(0,6).reduce((n,r)=>n+r.operations,0))}, из них высокого риска ${rows.slice(0,6).reduce((n,r)=>n+r.high,0)}.</p></div>`
}
const breakdowns=()=>`<section class="register breakdowns"><div class="register-intro">${detailHead('Каналы, города, часы и возраст счетов','Город, канал и возраст счёта сами по себе высокий риск не дают: нужен признак поведения. Нажмите на канал или город, чтобы отобрать операции в таблице ниже.')}
  <div class="legend"><span>${dot('var(--bar)')}Все операции</span><span>${dot(colors[2])}Высокий риск, 70+</span></div></div>
  <div class="breakdown-grid">${breakdown('Канал','channel',d.facts.channel,'channel')}${breakdown('Возраст счёта отправителя','sender_account_age_days',d.facts.age)}${breakdown('Город','city',d.facts.city,'city')}${hourChart(d.facts.hour)}</div></section>`
