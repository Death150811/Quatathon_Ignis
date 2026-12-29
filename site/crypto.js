'use strict'
// Раздел «Крипто»: второй CSV с переводами кошельков и его связи с банковскими счетами.
let wallets=null // {name, sample, data}: разобранный крипто-файл, живёт до смены банковского файла

// Строка на экранах дела и счёта о надёжных связях с кошельками.
function walletNote(accounts){
  const links=wallets?.data.links.filter(x=>x.reliable&&accounts.includes(x.account))||[]
  if(!links.length)return ''
  return `<p class="notice">Возможные связи с крипто-кошельками: ${links.slice(0,4).map(x=>`${esc(x.account)} и ${esc(x.wallet)} (${esc(x.confidence)} надёжность)`).join(', ')}.${wallets.sample?' Кошельки из учебного файла, он выдуман.':''} <a href="#crypto">Подробнее</a></p>`
}
async function openWallets(file){
  const place=$('#wallet-result'),progress=text=>{if(place.isConnected)place.innerHTML=waiting(text)}
  const asked=engine.file
  progress('Сопоставляем переводы')
  try{
    let data
    if(file)data=await askPython(asked,'crypto',await file.arrayBuffer(),progress)
    else if(asked.demo)data=await ask('crypto','sample')
    else data=await askPython(asked,'crypto',await fetchFile('crypto_demo_synthetic.csv','arrayBuffer'),progress)
    if(asked!==engine.file)return
    if(data.error)place.innerHTML=`<p class="notice warning">Крипто-файл не загружен. ${esc(data.error)}</p>`
    else{wallets={name:file?.name||'crypto_demo_synthetic.csv',sample:!file,data};if(place.isConnected)cryptoPage()}
  }catch(error){if(place.isConnected)place.innerHTML=`<p class="notice warning">${esc(error.message)}</p>`}
}
function cryptoPage(){
  page.innerHTML=`<section class="panel">${detailHead('Переводы криптовалюты')}<p>Загрузите второй CSV с переводами крипты. Ищем банковские переводы той же суммы (разница до 1,5%) в пределах 30 минут: так выглядит покупка или продажа крипты у человека.</p>
    <p class="muted">Колонки: <code>timestamp, wallet_from, wallet_to, amount_kzt</code> (сумма в тенге). Только учебные или тестовые данные. К блокчейну сайт не подключается, файл остаётся на устройстве.</p>
    <div class="row wallet-actions"><label class="button">${icon('upload',17)}Выбрать крипто-CSV<input id="wallet-file" type="file" accept=".csv,text/csv"></label>${btn('walletSample','Открыть учебный крипто-файл','','primary')}<a class="text-link" href="crypto_demo_synthetic.csv" download>Скачать учебный файл</a></div></section>
    <div id="wallet-result">${wallets?walletResult(wallets):`<p class="notice">Файл ещё не выбран. Учебный файл подходит к операциям демо-файла.</p>`}</div>`
  $('#wallet-file').onchange=e=>e.target.files[0]&&openWallets(e.target.files[0])
}
function walletResult({name,sample,data}){
  const {links}=data,reliable=links.filter(x=>x.reliable).length
  return `${sample?'<p class="notice warning"><b>Учебный пример.</b> Эти крипто-переводы выдуманы командой и нарочно подогнаны под операции демо-файла, чтобы показать работу модуля. Это не результат анализа настоящих данных.</p>':''}
  ${data.warnings.map(w=>`<p class="notice warning">${esc(w)}</p>`).join('')}
  <section class="section-stats">${stat('Переводов крипты',fmt(data.transfers),esc(name))}${stat('Кошельков',fmt(data.wallets),'Уникальные номера')}${stat('Связей со счетами',reliable,'Высокая и средняя надёжность')}</section>
  ${links.length?`<section class="register"><div class="register-intro">${detailHead('Связи счетов с кошельками','Откройте строку, чтобы увидеть, какие переводы совпали.')}</div><div class="wallet-links">
    ${links.map(x=>`<details class="wallet-link"><summary><span class="wallet-pair"><b>${esc(x.account)}</b>${badge(x.risk)}<i class="wallet-line ${x.reliable?'':'weak'}"></i><b>${esc(x.wallet)}</b></span><span class="wallet-side">${esc(x.side)}</span><span class="confidence c-${x.reliable?x.confidence==='высокая'?'high':'mid':'low'}">${esc(x.confidence)} надёжность</span></summary>
      <ul>${x.lines.map(line=>`<li>${withOperations(line)}</li>`).join('')}</ul><p class="muted">Совпадений: ${x.matches}. Случайно ожидается: ${esc(x.chance)}. ${btn('account','Открыть счёт '+esc(x.account),x.account,'link')}</p></details>`).join('')}</div>
    <p class="register-note">В столбце «Случайно ожидается» видно, сколько таких совпадений получилось бы само собой: чем меньше, тем надёжнее. Для высокой надёжности нужно не меньше двух совпадений, но и тогда кошелёк надо подтвердить запросом.</p></section>`:'<p class="notice">Ни один перевод крипты не совпал по времени и сумме с банковским.</p>'}
  ${data.peels.length?`<section class="register"><div class="register-intro">${detailHead('Крупный остаток переходит с кошелька на кошелёк','На каждом шаге отделяют малую часть, а почти всё идёт дальше: так запутывают след.')}</div>
    ${data.peels.map(p=>`<div class="peel"><div class="route-account-list">${p.wallets.map(w=>`<span>${esc(w)}</span>`).join('<i></i>')}</div><p>Было ${money(p.start)}, стало ${money(p.end)}, по пути отделено <b>${money(p.peeled)}</b></p><small>Переводы: ${p.ids.map(esc).join(', ')}</small></div>`).join('')}</section>`:''}`
}
