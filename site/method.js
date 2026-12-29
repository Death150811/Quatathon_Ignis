'use strict'
// Раздел «Методология»: как получается оценка, как это проверяли, где система ошибается.
// Тексты и цифры проверок приходят из content.json: его собирает scripts/build_site.py из
// методологии приложения и отчётов docs/, чтобы не держать вторую копию.
const LABELLED='labelled_demo_synthetic.csv'
const comma=v=>String(v).replace('.',',')

// --- Качество по разметке --------------------------------------------------------------------
// Короткая строка на «Обзоре», если в файле есть разметка.
const qualityLine=()=>d.quality?`<p class="notice">В файле есть разметка (колонка <code>${esc(d.quality.column)}</code>): точность ${percent(d.quality.precision)}, найдено ${percent(d.quality.recall)}. <a href="#method">Ошибки и пропуски смотрите в «Методологии»</a></p>`:''
function qualitySection(){
  const q=d.quality
  if(!q)return `<section class="panel" id="quality">${detailHead('Качество правил на этом файле')}<p>В этом файле нет разметки, поэтому точность и полнота неизвестны. Если в CSV есть колонка <code>is_suspicious</code>, <code>is_fraud</code> или <code>label</code> (1 значит подозрительная), здесь появится измерение точности. Сами правила эту колонку не видят.</p><div class="row">${btn('labelled','Открыть размеченный синтетический пример')}</div></section>`
  const rows=(ids,none)=>ids.length?table(ids.slice(0,200).map(k=>byId.get(k)),{...txCols,reasons:'Причины'})+(ids.length>200?`<p class="register-note">Показаны первые 200 из ${fmt(ids.length)}.</p>`:''):`<p class="register-note">${none}</p>`
  return `<section class="register" id="quality"><div class="register-intro">${detailHead('Качество правил на этом файле',`Разметка из колонки «${esc(q.column)}», правила её не видят. Подозрительной считаем операцию с оценкой 70 и выше.`)}
    ${filename===LABELLED?'<p class="notice warning"><b>Синтетический пример.</b> Переводы и разметку придумала команда. Цифры показывают, как считается качество, и не говорят о точности на настоящих данных.</p>':''}
    <div class="facts"><div class="fact"><span>Точность (precision)</span><b>${percent(q.precision)}</b><small>какая доля отмеченных действительно подозрительна</small></div><div class="fact"><span>Найдено (recall)</span><b>${percent(q.recall)}</b><small>какая доля подозрительных найдена</small></div><div class="fact"><span>Пропущено</span><b>${q.missed.length} из ${q.positives}</b></div><div class="fact"><span>Ложных тревог</span><b>${q.false_alarms.length} из ${q.clean}</b></div>
    <p>Если проверять и средний риск (40+): точность ${percent(q.softer.precision)}, найдено ${percent(q.softer.recall)}.</p></div></div>
    <details class="later"><summary>Пропуски: ${q.missed.length}</summary>${rows(q.missed,'Пропусков нет.')}</details>
    <details class="later"><summary>Ложные тревоги: ${q.false_alarms.length}</summary>${rows(q.false_alarms,'Ложных тревог нет.')}</details></section>`
}

// --- Методология -----------------------------------------------------------------------------
const textTable=(head,rows,numbers=[])=>`<div class="scroll"><table class="text-table"><thead><tr>${head.map((h,i)=>`<th class="${numbers.includes(i)?'num':''}">${h}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map((v,i)=>`<td class="${numbers.includes(i)?'num':''}">${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
function checksSection(){
  const c=content.checks
  return `<section class="method-checks">${detailHead('Как мы это проверяли')}<div class="check-cards">
    <div><strong>${comma(c.recall)}%</strong><h3>подозрительных операций найдено</h3><p>${fmt(c.files)} синтетических файлов с заранее известными схемами, ${operations(c.operations)}. Ложных тревог ${comma(c.false_alarms)}%, точность ${comma(c.precision)}%. Оценка оптимистичная: схемы придумали авторы правил.</p></div>
    <div><strong>${c.early} из ${c.total}</strong><h3>схем демо-файла дали сигнал раньше последнего перевода</h3><p>Файл проигран заново: на каждом шаге система видела только прошлое.</p></div>
    <div><strong>неизвестна</strong><h3>точность на файле организаторов</h3><p>В нём не отмечено, какие операции действительно подозрительны, поэтому сравнить не с чем.</p></div></div>
    <details class="later"><summary>Что находит и что пропускает на синтетических файлах</summary><div class="method-columns">${textTable(['Подложенная схема','Найдено','Операций'],c.schemes.map(r=>r.map(esc)),[1,2])}${textTable(['Честные операции','Ложно отмечено','Операций'],c.honest.map(r=>r.map(esc)),[1,2])}</div></details>
    <details class="later"><summary>Если смотреть демо-файл вживую: на каком переводе был бы сигнал</summary><div class="method-columns">${textTable(['Дело','Схема','Переводов','Первый сигнал на','До последнего перевода'],c.cases.map(r=>r.map(esc)),[2,3,4])}<div>${textTable(['Что измерено','Операций'],c.timing.map(r=>r.map(esc)),[1])}<p class="register-note">Тревога была, но потом снята: ${c.dropped.map(esc).join(', ')}.</p></div></div></details></section>`
}
function ownRule(){
  const found=tx.filter(t=>t.rules.includes('impossible_travel')).sort(ranked)
  return `<section class="panel prose">${detailHead('Невозможное перемещение')}<div class="text-columns">${content.method.travel}</div>
    ${found.length?textTable(['Операция','Счёт','Риск','Объяснение'],found.slice(0,50).map(t=>[link('tx',t.transaction_id),link('account',t.sender_account),badge(t.risk_score),esc(t.signals.find(s=>s.rule==='impossible_travel').text)])):'<p class="notice">В этом файле таких операций нет.</p>'}</section>`
}
function method(){
  const cards=[['0-39','Низкий','Признаков нет или они слабые.'],['40-69','Средний','Стоит посмотреть внимательнее.'],['70-100','Высокий','Проверить в первую очередь.']]
  page.innerHTML=`<section class="method-intro"><div>${detailHead('Как получается оценка')}<p>Каждое правило описывает поведение в переводах. Его вес умножается на силу признака, и вклады усиливают друг друга.</p><p>Два признака по 50 дают 75: первый закрыл половину пути до 100, второй половину остатка. Оценка говорит, что проверить раньше. Вероятность мошенничества она не показывает.</p></div><div class="formula-card"><span>Формула оценки</span><strong>100 * (1 - (1 - вклад 1) * (1 - вклад 2) * ...)</strong><p>Вклад это вес правила, умноженный на силу признака</p></div></section>
    <div class="risk-levels">${cards.map(([range,title,sub],i)=>`<section style="--level-color:${colors[i]}"><span class="level-range">${range}</span><h3>${title} риск</h3><p>${sub}</p></section>`).join('')}</div>
    <section class="method-guard">${icon('lock',22)}<div><h3>Нужен признак поведения</h3><p>Город, возраст счёта и подсказка модели без поведенческих признаков не дают оценку выше 69. Канал сам риска не добавляет, он меняет только силу признака «Невозможное перемещение».</p></div></section>
    ${checksSection()}
    <div class="pair"><section class="panel prose">${detailHead('Как ищем цепочки посредников')}${content.method.chains}</section>
    <section class="panel prose">${detailHead('Как собираются схемы')}<ul><li>В дело попадают операции с оценкой 70 и выше, которые правила связали друг с другом. «Где деньги сейчас» посчитано примерно: пришедшие деньги тратятся первыми, смотрим на 72 часа.</li><li>Чтобы найти первый сигнал, файл проигрывается заново, и на каждом шаге оценки считаются только по уже случившимся операциям.</li><li>Прогноз показывает, сколько денег ещё лежит на счёте через столько-то минут. Срок следующего перевода берём из других дел, само дело в расчёт не входит.</li><li>Связь с кошельком ищется по паре переводов, денег и крипты, в пределах 30 минут с расхождением сумм до 1,5%. Одиночное совпадение может быть случайным и помечается как слабое.</li></ul></section></div>
    <section class="panel prose">${detailHead('Как очередь подстраивается под ваши решения')}<div class="text-columns">${content.method.learning}</div></section>
    ${ownRule()}
    <section class="rule-register">${detailHead('Что учитывает система','Откройте правило: пояснение, возможное обычное объяснение и сколько раз оно сработало в этом файле.')}${Object.values(d.rules).map(r=>`<details class="rule-item"><summary><span>${esc(r.title)}${r.own?'<small>Авторский признак</small>':''}</span><span class="rule-weight">Вес ${fmt(r.weight)}</span></summary><div><p>${esc(r.description)}</p>${r.innocent?`<div class="rule-context"><b>Возможное объяснение</b><p>${esc(r.innocent)}.</p></div>`:''}<p class="rule-stat" data-rule="${r.id}"></p></div></details>`).join('')}<div id="combinations"></div></section>
    <section class="panel prose wide-list">${detailHead('Где система может ошибаться')}${content.method.limits}<p class="muted">${esc(content.ethics)}</p></section>
    ${qualitySection()}`
  fillRules()
}
async function fillRules(){
  const place=$('#combinations')
  try{
    const {stats,combinations}=await ask('rules')
    if(!place.isConnected)return
    for(const s of stats)$(`[data-rule="${s.rule}"]`).textContent=`В этом файле сработало: ${operations(s.operations)}, из них 70+: ${fmt(s.high_risk)}. Только благодаря этому признаку оценку 70+ получили: ${fmt(s.high_only_thanks_to_rule)}.`
    if(combinations.length)place.innerHTML=`<details class="rule-item"><summary><span>Самые частые сочетания признаков в операциях 70+</span></summary>${textTable(['Сочетание','Операций'],combinations.map(c=>[esc(c.combination)||'только подсказка модели',fmt(c.operations)]),[1])}</details>`
  }catch(error){console.error(error)}
}
