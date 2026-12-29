'use strict'
// Помощник: вопрос обычными словами -> отбор по открытому файлу. Без интернета и языковых моделей.
// Тот же разбор, что в trace_lite/command.py, и тот же словарь (content.json). Одинаковые ответы
// обеих версий сверяет tests/test_command.py.
;(root=>{
const START='(?<![а-яa-z0-9])',END='(?![а-яa-z0-9])'
const word=pattern=>`${START}(?:${pattern})${END}`
const quote=text=>text.replace(/[.*+?^${}()|[\]\\-]/g,'\\$&')
const groups=v=>{ // как money() в Python: до целых, чётное при половине
  let n=Math.floor(v);const part=v-n
  if(part>.5||part===.5&&n%2)n++
  return String(n).replace(/\B(?=(\d{3})+$)/g,root.TraceCommand.gap)
}
const money=v=>groups(v)+root.TraceCommand.gap+'₸'
const plural=(n,one,few,many)=>n%10===1&&n%100!==11?one:n%10>=2&&n%10<=4&&(n%100<12||n%100>14)?few:many
const two=n=>String(n).padStart(2,'0')
const value=(digits,unit='')=>{
  const number=+digits.replaceAll(' ','').replace(',','.')
  return number*(unit.startsWith('м')?1e6:'тк'.includes(unit[0]||'-')?1e3:1)
}
const cityStem=city=>quote(city.toLowerCase().replaceAll('ё','е').replace(/[аеиоуыэюяйь]$/,''))+'[а-я]{0,3}'

class Text{
  constructor(text){this.left=' '+text.toLowerCase().replaceAll('ё','е').replace(/\s+/g,' ').trim()+' '}
  take(pattern){
    const found=new RegExp(pattern).exec(this.left)
    if(found)this.left=this.left.slice(0,found.index)+' '+this.left.slice(found.index+found[0].length)
    return found
  }
}

function parse(text,file,words){
  const {MORE,LESS,NUMBER}=words.parts,rest=new Text(text),got={understood:[],ids:[],accounts:[]},say=x=>got.understood.push(x)
  const month=name=>/^\d+$/.test(name)?+name:1+words.months.findIndex(m=>new RegExp(`^(?:${m})$`).test(name))
  const pick=key=>{const found=words[key].find(([,pattern])=>rest.take(word(pattern)));if(found)got[key]=found[0]}
  let found
  // Номера операций и счетов, которые есть в файле.
  const sides={от:'sender',с:'sender',со:'sender',из:'sender',на:'receiver',к:'receiver'}
  for(const token of rest.left.match(/[a-zа-я0-9_-]+/g)||[]){
    const name=file.names.get(token)
    if(!name||!/\d/.test(token))continue
    const side=rest.take(`${START}(?:(от|с|со|из|на|к) )?${quote(token)}${END}`)
    if(file.byId.has(name))got.ids.push(name)
    else got.accounts.push([name,sides[side?.[1]]||''])
  }
  if(found=rest.take(START+'дел[а-я]* ?(?:№|номер)? ?(\\d+)'+END))got.case=+found[1]
  pick('intent')
  if(rest.take(word(words.young))){got.young=words.young_days;say(`счёт отправителя моложе ${words.young_days} дней`)}
  // Риск
  for(const [title,pattern,low,high] of words.risk)if(rest.take(word(pattern))){got.risk=[low,high];say(title);break}
  if(found=rest.take(`${START}(?:риск|оценк)[а-я]* ?(${MORE}|${LESS}) (\\d+)${END}`)){
    const edge=+found[2],up=new RegExp(`^${MORE}$`).test(found[1])
    got.risk=up?[edge,100]:[0,edge];say(`оценка ${up?'от':'до'} ${edge}`)
  }
  // Время суток и даты
  if(found=rest.take(`${START}с (\\d\\d?)(?::00)? до (\\d\\d?)(?::00)? ?(?:час[а-я]*|утра|ночи)?${END}(?! ?(?:тыс|млн|₸))`)){
    got.hours=[+found[1],+found[2]];say(`время с ${+found[1]}:00 до ${+found[2]}:00`)
  }
  const dates=[],months=words.months.join('|')
  if(found=rest.take(`${START}(?:с|от) (\\d\\d?) (?:по|до) (\\d\\d?) (${months})[а-я]*${END}`))dates.push([month(found[3]),+found[1]],[month(found[3]),+found[2]])
  while(found=rest.take(`${START}(\\d\\d?)\\.(\\d\\d)(?:\\.\\d{2,4})?${END}`)||rest.take(`${START}(\\d\\d?) (${months})[а-я]*${END}`))dates.push([month(found[2]),+found[1]])
  if(dates.length){
    dates.sort((a,b)=>a[0]-b[0]||a[1]-b[1])
    const first=dates[0],last=dates.at(-1);got.dates=[first,last]
    say(`${two(first[1])}.${two(first[0])}`+(first+''!==last+''?` - ${two(last[1])}.${two(last[0])}`:''))
  }
  // Суммы
  let low=null,high=null
  if(found=rest.take(`${START}(?:от|между) ${NUMBER} (?:до|и) ${NUMBER}${END}`)){low=value(found[1],found[2]||found[5]);high=value(found[4],found[5])}
  else for(const pattern of [MORE,LESS]){
    found=rest.take(`${START}${pattern} (?:чем |на )?(?=${NUMBER})(?:\\d{4,}|\\d[\\d ]*(?:[.,]\\d+)? ?(?:тыс|млн|миллион|к${END}|т${END}|₸|тенге|тг)|\\d{1,3}(?: \\d{3})+)[а-я.]*(?: ?(?:₸|тенге|тг))?${END}`)
    if(found&&pattern===MORE)low=value(found[1],found[2]);else if(found)high=value(found[1],found[2])
  }
  if(low!==null){got.low=low;say('сумма от '+money(low))}
  if(high!==null){got.high=high;say('сумма до '+money(high))}
  for(const [title,pattern,from,to] of words.hours)if(!got.hours&&rest.take(word(pattern))){got.hours=[from,to];say(title)}
  for(const [title,pattern,week] of words.days)if(!got.days&&rest.take(word(pattern))){got.days=week;say(title)}
  for(const city of file.cities)if(rest.take(`${START}(?:в |из |город[а-я]* )?${cityStem(city)}${END}`)){got.city=city;say('город '+city);break}
  for(const key of ['role','kind','channel'])pick(key)
  if(got.channel)say('канал: '+file.channels[got.channel])
  if(got.role)say('роль: '+got.role.toLowerCase())
  if(found=rest.take(`${START}(?:топ|перв(?:ые|ых)|(?=\\d+ сам)) ?(\\d+)${END}`)){got.limit=+found[1];got.largest=true}
  for(const [key,name] of [['largest','largest'],['cases','cases'],['accounts','of_accounts']])if(rest.take(word(words[key])))got[name]=true
  while(rest.take(word(words.stop)));
  got.unknown=rest.left.match(/[a-zа-я0-9][a-zа-я0-9\-_.]*/g)||[]
  return got
}

const FILTERS=['low','high','risk','hours','dates','days','city','channel','young','largest']
const answer=(view,text='',understood=[],ids=[],question='')=>({view,text,understood,unknown:[],ids,question})
const total=items=>items.reduce((n,t)=>n+t.amount,0)
function decide(got,file,decided){
  const {cases}=file,asked=got.intent,filters=FILTERS.filter(k=>k in got)
  if(got.ids.length){
    const t=file.byId.get(got.ids[0]),[reason]=t.reasons
    return answer('operation',`${t.transaction_id}: ${money(t.amount)}, оценка ${t.risk_score}. ${reason[0].toUpperCase()+reason.slice(1)}.`,['операция '+t.transaction_id],[t.transaction_id])
  }
  if('case' in got){
    const c=cases[got.case-1]
    return c?answer('case',`${c.summary}. ${c.check}`,['дело '+c.number],[c.number]):answer('cases',`Дела ${got.case} нет: в файле ${cases.length}.`,[],cases.map(c=>c.number))
  }
  if(got.accounts.length&&!filters.length){
    const a=file.byAcc.get(got.accounts[0][0])
    return answer('account',`${a.account}: оценка ${a.risk_score}, роль ${a.role.toLowerCase()}. Получено ${money(a.received_sum)}, отправлено ${money(a.sent_sum)}.`,['счёт '+a.account],[a.account],['why','money','check','innocent'].includes(asked)?asked:'why')
  }
  if(['forecast','method','help'].includes(asked)&&!filters.length)return answer(asked)
  if(!filters.length&&!got.kind&&!got.role&&(asked==='next'||asked==='start'&&decided.size)){
    const [text,order]=root.TraceLearning.advice(file,decided)
    return answer('cases',text,[],order)
  }
  if(got.kind||!filters.length&&!got.role&&(got.cases||['start','check'].includes(asked))){
    const found=cases.filter(c=>!got.kind||c.kind===got.kind)
    return answer('cases',found.length?`${found.length} ${plural(found.length,'дело','дела','дел')} на ${money(total(found))}. Сверху самые серьёзные.`:'Таких дел в файле нет.',got.kind?['вид схемы: '+file.kinds[got.kind].toLowerCase()]:[],found.map(c=>c.number))
  }
  if(got.role||got.of_accounts&&filters.every(k=>['risk','largest'].includes(k))){
    const [low,high]=got.risk||[0,100]
    const found=file.accounts.filter(a=>a.risk_score>=low&&a.risk_score<=high&&(!got.role||a.role===got.role)).slice(0,got.limit)
    return answer('accounts',found.length?`${found.length} ${plural(found.length,'счёт','счёта','счетов')}. Сверху самая высокая оценка.`:'Таких счетов в файле нет.',[],found.map(a=>a.account))
  }
  return filters.length?rows(got,file):answer('help')
}
function rows(got,file){
  const notes=[],between=(v,[a,b])=>v>=a&&v<=b
  let found=file.tx.filter(t=>{
    const hour=+t.timestamp.slice(11,13),day=+t.timestamp.slice(5,7)*100+ +t.timestamp.slice(8,10),[from,to]=got.hours||[]
    return !('low' in got&&t.amount<got.low)&&!('high' in got&&t.amount>got.high)&&!(got.risk&&!between(t.risk_score,got.risk))
      &&!(got.hours&&!(from<to?hour>=from&&hour<to:hour>=from||hour<to))
      &&!(got.days&&!got.days.includes((new Date(t.timestamp.slice(0,10)+'T00:00:00Z').getUTCDay()+6)%7))
      &&!(got.dates&&!between(day,got.dates.map(([m,d])=>m*100+d)))
      &&!(got.city&&t.city!==got.city)&&!(got.channel&&t.channel!==got.channel)
      &&!(got.young&&!between(t.sender_account_age_days,[0,got.young-1]))
      &&got.accounts.every(([name,side])=>side!=='receiver'&&t.sender_account===name||side!=='sender'&&t.receiver_account===name)
  })
  for(const [name,side] of got.accounts)notes.push(({sender:'от ',receiver:'на ','':'счёт '})[side]+name)
  const [a,b]=got.largest?['amount','risk_score']:['risk_score','amount']
  found.sort((x,y)=>y[a]-x[a]||y[b]-x[b]||(x.transaction_id<y.transaction_id?-1:1))
  if(got.largest)notes.push('сначала крупные')
  if('limit' in got){found=found.slice(0,got.limit);notes.push('первые '+got.limit)}
  if(!found.length)return answer('operations','Таких операций в файле нет.',notes)
  const n=found.length
  return answer('operations',`${n} ${plural(n,'операция','операции','операций')} на ${money(total(found))}. Высокий риск у ${found.filter(t=>t.risk_score>=70).length}.`,notes,found.map(t=>t.transaction_id))
}
// Открытый файл в виде, удобном для разбора вопросов.
function prepare(data,content){
  const byId=new Map(data.tx.map(t=>[t.transaction_id,t])),byAcc=new Map(data.accounts.map(a=>[a.account,a]))
  return {tx:data.tx,accounts:data.accounts,cases:data.cases,channels:data.channels,kinds:content.kinds,byId,byAcc,words:content.words,rules:data.rules,trait_rules:data.trait_rules,
    names:new Map([...byId.keys(),...byAcc.keys()].sort().map(x=>[x.toLowerCase(),x])),
    cities:[...new Set(data.tx.map(t=>t.city))].filter(Boolean).sort((a,b)=>b.length-a.length||(a<b?-1:1))}
}
function reply(file,text,decided=new Map()){
  const got=parse(text,file,file.words),result=decide(got,file,decided)
  return {...result,understood:[...got.understood,...result.understood],unknown:got.unknown}
}
root.TraceCommand={prepare,reply,gap:' '}
})(globalThis)
