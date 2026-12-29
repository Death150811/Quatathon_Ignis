'use strict'
// Помощник: строка вопроса в верхней панели и страница ответа. Сам разбор вопроса в command.js.
let asked='',finder=null,answerRows=[]
const ANSWER_ROWS=50

function askPage(){
  if(!asked){page.innerHTML=`<section class="panel answer"><h2>Например</h2><div class="examples">${examples()}</div>
    <p class="muted">Помощник понимает номера счетов и операций, суммы, даты, время суток, города, каналы, роли, уровни риска и виды схем. Если чего-то не понял, так и напишет.</p></section>`;return}
  const r=TraceCommand.reply(finder,asked,decisions())
  const chips=r.understood.length||r.unknown.length?`<div class="chips">${r.understood.map(x=>`<span>${esc(x)}</span>`).join('')}${r.unknown.map(x=>`<span class="odd">не понял: ${esc(x)}</span>`).join('')}</div>`:''
  page.innerHTML=`<section class="panel answer"><p class="muted">Вы спросили: ${esc(asked)}</p>${chips}<div id="reply"></div></section>`
  showReply(r,$('#reply'))
}
const examples=()=>content.examples.map(x=>btn('example',esc(x),x)).join('')
function showReply(r,host){
  const said=`<p class="said">${esc(r.text)}</p>`,more=(n,word)=>n>ANSWER_ROWS?`<p class="register-note">Показаны первые ${ANSWER_ROWS} из ${fmt(n)}${word}.</p>`:''
  answerRows=[]
  if(r.view==='operations'){
    answerRows=r.ids
    host.innerHTML=said+(r.ids.length?`<div class="row" style="margin:10px 0">${btn('answerCsv',icon('download')+'Скачать CSV')}</div>`+table(r.ids.slice(0,ANSWER_ROWS).map(k=>byId.get(k)),{...txCols,reasons:'Причины'})+more(r.ids.length,', все в CSV'):'')
  }else if(r.view==='accounts')host.innerHTML=said+(r.ids.length?table(r.ids.slice(0,ANSWER_ROWS).map(k=>byAcc.get(k)),accCols)+more(r.ids.length,''):'')
  else if(r.view==='cases'||r.view==='case')host.innerHTML=said+(r.ids.length?`<div class="case-list" style="margin-top:12px">${r.ids.map(n=>caseRow(d.cases[n-1],TraceLearning.hint(d,d.cases[n-1],decisions()).text)).join('')}</div>`:'')
  else if(r.view==='operation')host.innerHTML=said+`<div class="row" style="margin-top:12px">${btn('tx','Открыть операцию',r.ids[0],'primary')}${caseButton(caseOf(c=>c.tids.includes(r.ids[0])))}</div>`
  else if(r.view==='account'){
    const [id]=r.ids
    host.innerHTML=said+`<div class="row" style="margin:12px 0">${btn('account','Открыть счёт',id,'primary')}${btn('showGraph','Соседи на графе',id)}${d.cases.filter(c=>c.accounts.includes(id)).slice(0,3).map(caseButton).join('')}</div><h3>${esc(d.questions[r.question])}</h3><div id="answer">${waiting('Собираем ответ')}</div>`
    activeAccount=id;question=r.question;showAnswer()
  }else if(r.view==='forecast'||r.view==='method')host.innerHTML=`<p class="said">Ответ на странице «${pages[r.view]}».</p><p style="margin-top:12px"><a class="button primary" href="#${r.view}">Открыть</a></p>`
  else host.innerHTML=`<p class="said">Такой вопрос я пока не понимаю. Попробуйте так:</p><div class="examples" style="margin-top:12px">${examples()}</div>`
}
function sendQuestion(text){
  asked=text.trim();$('#ask-field').value=asked;$('#ask-field').blur();hideHints();go('ask')
}
const hideHints=()=>{$('#hints').hidden=true}
function bindHelper(){
  const field=$('#ask-field'),hints=$('#hints'),button=$('#ask-form .go'),key=$('#ask-form kbd')
  if(/Mac|iPhone|iPad/.test(navigator.platform))key.textContent='⌘ K'
  const refresh=()=>{
    button.hidden=!field.value.trim();key.hidden=!button.hidden
    hints.hidden=!!field.value.trim()||!content||document.activeElement!==field
    if(!hints.hidden)hints.innerHTML='<p>Спросите обычными словами</p>'+examples()
  }
  field.onfocus=field.oninput=refresh
  $('.finder').addEventListener('focusout',e=>{if(!$('.finder').contains(e.relatedTarget))hideHints()})
  hints.onmousedown=e=>e.preventDefault() // поле не теряет фокус раньше, чем сработает нажатие
  $('#ask-form').onsubmit=e=>{e.preventDefault();if(d&&field.value.trim())sendQuestion(field.value)}
  document.addEventListener('keydown',e=>{
    if((e.ctrlKey||e.metaKey)&&['k','л'].includes(e.key.toLowerCase())){e.preventDefault();if(!modal.open){field.focus();field.select()}}
    else if(e.key==='Escape'&&document.activeElement===field)field.blur()
    else if(['ArrowDown','ArrowUp'].includes(e.key)&&!hints.hidden){
      const items=[...hints.querySelectorAll('button')],at=items.indexOf(document.activeElement)+(e.key==='ArrowDown'?1:-1)
      e.preventDefault();(items[at]||field).focus()
    }
  })
}
