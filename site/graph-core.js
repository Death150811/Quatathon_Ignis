/* A shared, deterministic graph model for the screen and vector PDF. */
(function(root){
'use strict'
const unique=a=>[...new Set(a)]
function build(rows,accounts,{center='',route=false,maxNodes=36,plan=rows}={}){
  const lookup=accounts instanceof Map?accounts:new Map(accounts.map(a=>[a.account,a]))
  // plan — весь маршрут: места узлов не меняются, пока его показывают по шагам.
  const names=unique(plan.flatMap(t=>[t.sender_account,t.receiver_account]))
  if(center&&!names.includes(center)&&lookup.has(center))names.push(center)
  if(!route)names.sort((a,b)=>(lookup.get(b)?.risk_score||0)-(lookup.get(a)?.risk_score||0)||a.localeCompare(b))
  if(center){const index=names.indexOf(center);if(index>=0)names.splice(index,1);names.unshift(center)}
  const shown=names.slice(0,maxNodes),w=1000
  let h=580,columns=[],xy=new Map()
  if(route){
    const circular=plan.length>1&&plan.at(-1).receiver_account===plan[0].sender_account
    h=circular?500:360
    shown.forEach((id,i)=>{
      if(circular){const angle=i/shown.length*Math.PI*2-Math.PI/2;xy.set(id,[w/2+300*Math.cos(angle),h/2+155*Math.sin(angle)])}
      else xy.set(id,[80+i*(w-160)/Math.max(1,shown.length-1),h/2])
    })
  }else if(center){
    const incoming=new Set(rows.filter(t=>t.receiver_account===center).map(t=>t.sender_account))
    const outgoing=new Set(rows.filter(t=>t.sender_account===center).map(t=>t.receiver_account))
    const map=new Map()
    for(const id of shown){
      const col=id===center?0:incoming.has(id)?-1:outgoing.has(id)?1:
        rows.some(t=>t.sender_account===id&&incoming.has(t.receiver_account))?-2:2
      if(!map.has(col))map.set(col,[])
      map.get(col).push(id)
    }
    const outer=map.has(-2)||map.has(2)
    const longest=Math.max(...[...map.values()].map(a=>a.length)),deep=outer?12:longest>24?8:6,most=Math.min(deep,longest)
    h=outer?Math.max(470,(most+1)*62+95):Math.max(470,Math.min(650,most*85+80))
    for(const [col,ids] of map){
      const base=w/2+col*(outer?190:325)
      columns.push({x:base,label:col===0?'Выбранный счёт':(col<0?'Входящие':'Исходящие')+(outer?Math.abs(col)===1?', 1 шаг':', 2 шаг':'')})
      const subcols=Math.ceil(ids.length/deep),spread=outer?75:Math.min(95,240/Math.max(1,subcols-1))
      ids.forEach((id,i)=>{const x=base+((i%subcols)-(subcols-1)/2)*spread,y=55+(h-95)/(Math.ceil(ids.length/subcols)+1)*(Math.floor(i/subcols)+1);xy.set(id,[x,y])})
    }
  }else{
    shown.forEach((id,i)=>{const angle=i/shown.length*Math.PI*2;xy.set(id,[w/2+350*Math.cos(angle),h/2+215*Math.sin(angle)])})
    const links=rows.filter(t=>xy.has(t.sender_account)&&xy.has(t.receiver_account))
    for(let k=0;k<150;k++){
      const force=new Map(shown.map(id=>[id,[0,0]]))
      shown.forEach((a,i)=>shown.slice(i+1).forEach(b=>{
        const p=xy.get(a),q=xy.get(b),dx=p[0]-q[0],dy=p[1]-q[1],dist=Math.max(1,Math.hypot(dx,dy))
        const strength=10000/(dist*dist)
        force.get(a)[0]+=dx*strength;force.get(a)[1]+=dy*strength;force.get(b)[0]-=dx*strength;force.get(b)[1]-=dy*strength
      }))
      for(const t of links){const a=t.sender_account,b=t.receiver_account,p=xy.get(a),q=xy.get(b),f=.004;force.get(a)[0]+=(q[0]-p[0])*f;force.get(a)[1]+=(q[1]-p[1])*f;force.get(b)[0]-=(q[0]-p[0])*f;force.get(b)[1]-=(q[1]-p[1])*f}
      for(const id of shown){const p=xy.get(id),f=force.get(id);p[0]=Math.max(85,Math.min(w-85,p[0]+Math.max(-10,Math.min(10,f[0]))));p[1]=Math.max(70,Math.min(h-70,p[1]+Math.max(-10,Math.min(10,f[1]))))}
    }
    // Push apart nearby labels after the layout settles.
    const inside=(v,edge,size)=>Math.max(edge,Math.min(size-edge,v))
    for(let k=0;k<400;k++)shown.forEach((a,i)=>shown.slice(i+1).forEach(b=>{
      const p=xy.get(a),q=xy.get(b),nearX=92-Math.abs(p[0]-q[0]),nearY=66-Math.abs(p[1]-q[1])
      if(nearX<=0||nearY<=0)return
      // Чаще двигаем туда, где путь короче; каждый третий проход — в другую сторону, чтобы не застрять у края.
      const axis=(nearX<nearY)===(k%3>0)?0:1,by=p[axis]<=q[axis]?-2:2,edge=axis?55:60,size=axis?h:w
      p[axis]=inside(p[axis]+by,edge,size);q[axis]=inside(q[axis]-by,edge,size)
    }))
  }
  const edges=new Map()
  for(const t of rows){
    if(!xy.has(t.sender_account)||!xy.has(t.receiver_account))continue
    const key=JSON.stringify([t.sender_account,t.receiver_account])
    if(!edges.has(key))edges.set(key,{a:t.sender_account,b:t.receiver_account,score:0,amount:0,count:0,tids:[]})
    const e=edges.get(key);e.score=Math.max(e.score,t.risk_score||0);e.amount+=t.amount;e.count++;e.tids.push(t.transaction_id)
  }
  const seen=route?new Set(rows.flatMap(t=>[t.sender_account,t.receiver_account])):xy
  const nodes=shown.filter(id=>seen.has(id)).map(id=>({...(lookup.get(id)||{account:id,risk_score:0,role:'Не определена'}),x:xy.get(id)[0],y:xy.get(id)[1],selected:id===center}))
  return {w,h,nodes,edges:[...edges.values()],columns,total:names.length,center,route}
}
const api={build}
if(typeof module==='object'&&module.exports)module.exports=api
else root.TraceGraph=api
})(typeof window==='object'?window:globalThis)
