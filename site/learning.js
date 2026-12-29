'use strict'
// Очередь дел, которая учится на решениях аналитика. Тот же расчёт, что в trace_lite/learning.py:
// одинаковый порядок и одинаковые фразы обеих версий сверяет tests/test_learning.py.
;(root=>{
const WIDTH=.4,SAME=.4,SINGLE=.3,LOWEST=.5,HIGHEST=.9,HIGH=70
const closeness=(a,b)=>Math.exp(-a.reduce((n,x,i)=>n+(x-b[i])**2,0)/(2*WIDTH**2))
const trust=c=>c.kind==='single'?SINGLE:LOWEST+(HIGHEST-LOWEST)*(c.score-HIGH)/(100-HIGH)
// data: открытый файл, decided: Map(номер дела -> подтвердилось ли подозрение)
function hint(data,c,decided){
  let votes=trust(c),all=1,like=0,best=0
  for(const [n,confirmed] of decided){
    if(n===c.number)continue
    const near=closeness(c.traits,data.cases[n-1].traits)
    all+=near;if(confirmed)votes+=near
    if(near>best||near===best&&n<like){best=near;like=n}
  }
  if(best<SAME)return {chance:votes/all,like:0,confirmed:false,text:''}
  const other=data.cases[like-1].traits,both=i=>Math.min(c.traits[i],other[i])
  const names=data.trait_rules.map((_,i)=>i).filter(i=>both(i)>0).sort((a,b)=>both(b)-both(a)||a-b).slice(0,2)
    .map(i=>`«${data.rules[data.trait_rules[i]].title}»`).join(' и ')
  const text=`Похоже на дело ${like}, где ${decided.get(like)?'подозрение подтвердилось':'перевод оказался обычным'}.`+(names?` Общее: ${names}.`:'')
  return {chance:votes/all,like,confirmed:decided.get(like),text}
}
function queue(data,decided){
  const left=data.cases.filter(c=>!decided.has(c.number)).map(c=>[c,hint(data,c,decided)]),mark=h=>Math.floor(h.chance*1000+.5)
  return decided.size?left.sort((a,b)=>mark(b[1])-mark(a[1])||a[0].number-b[0].number):left
}
function agreement(data,decided){
  const before=new Map();let hits=0,total=0
  for(const [n,confirmed] of decided){
    const h=hint(data,data.cases[n-1],before)
    if(h.like){total++;hits+=(h.chance>=.5)===confirmed}
    before.set(n,confirmed)
  }
  return [hits,total]
}
function advice(data,decided){
  const left=queue(data,decided)
  if(!left.length)return [decided.size?'Все дела этого файла разобраны.':'Дел в этом файле нет.',[]]
  const [c,h]=left[0]
  const text=decided.size?`Дальше дело ${c.number}. `+(h.text||'По вашим решениям оно важнее остальных, но явно похожих среди решённых пока нет.')
    :`Начните с дела ${c.number}, оно первое по оценке. Отметьте в нём решение, и порядок остальных дел начнёт подстраиваться.`
  return [text,left.map(([c])=>c.number)]
}
root.TraceLearning={hint,queue,agreement,advice}
})(globalThis)
