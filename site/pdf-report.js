/* Self-contained vector report. No image decoding, canvas or network requests. */
(function(root){
'use strict'
function build({jsPDF,font,account,notes,graph,sourceName=''}){
  if(!jsPDF||!font)throw new Error('Модуль PDF не загрузился. Обновите страницу и повторите.')
  const doc=new jsPDF({unit:'mm',format:'a4',compress:true,putOnlyUsedFonts:true})
  doc.addFileToVFS('trace.ttf',font)
  doc.addFont('trace.ttf','Trace','normal')
  doc.setFont('Trace')
  doc.setProperties({title:'TRACE Lite, счёт '+account.account,author:'TRACE Lite',subject:'Аналитическая справка по счёту'})
  const dark='#292e33',muted='#5f646a',lineColor='#d3d5d8',risk=['#5f646a','#9e4200','#ba1729']
  const riskColor=score=>risk[score>=70?2:score>=40?1:0]
  let y=20
  const room=height=>{if(y+height>276){doc.addPage();y=22}}
  function text(value,size=9.5,color=dark,gap=2){
    doc.setFontSize(size);doc.setTextColor(color)
    const lines=doc.splitTextToSize(String(value),176)
    for(const s of lines){room(size*.5+2);doc.text(s,17,y);y+=size*.48}
    y+=gap
  }
  text('TRACE Lite',11,muted,4)
  text('Справка по счёту '+account.account,18,dark,4)
  text(sourceName?'Источник: '+sourceName:'Анализ загруженных транзакций',8,muted,5)
  doc.setDrawColor(lineColor);doc.line(17,y,193,y);y+=9
  text('Риск '+account.risk_score+' из 100, '+account.level+', '+account.role,12,riskColor(account.risk_score),5)
  text('Высокая оценка означает приоритет проверки и не доказывает мошенничество. Решение принимает человек.',8,muted,6)
  for(const [title,items] of Object.entries(notes)){
    if(!items.length)continue
    room(22);y+=3;text(title,11,dark,3)
    for(const item of items)text('- '+item,9,muted,2)
  }
  doc.addPage();y=22
  text('Связи счёта',16,dark,3)
  text(account.account+', направление стрелок соответствует движению денег',8,muted,6)
  const model=graph,scale=Math.min(176/model.w,171/model.h),ox=(210-model.w*scale)/2,oy=y+4
  const pos=new Map(model.nodes.map(n=>[n.account,n]))
  doc.setFillColor('#f5f7f8');doc.setDrawColor(lineColor);doc.roundedRect(15,oy-3,180,model.h*scale+14,2,2,'FD')
  for(const e of model.edges){
    const a=pos.get(e.a),b=pos.get(e.b),x=ox+a.x*scale,py=oy+a.y*scale,u=ox+b.x*scale,v=oy+b.y*scale
    doc.setDrawColor(riskColor(e.score));doc.setLineWidth(e.score>=70?.32:.17)
    if(e.a===e.b){doc.ellipse(x,py-4.5,4,5);continue}
    const len=Math.hypot(u-x,v-py)||1,dx=(u-x)/len,dy=(v-py)/len,r=4
    const endX=u-dx*r,endY=v-dy*r
    doc.line(x+dx*r,py+dy*r,endX,endY)
    const size=1.4;doc.line(endX,endY,endX-dx*size+dy*.65,endY-dy*size-dx*.65);doc.line(endX,endY,endX-dx*size-dy*.65,endY-dy*size+dx*.65)
  }
  for(const n of model.nodes){
    const x=ox+n.x*scale,py=oy+n.y*scale,r=n.selected?4.4:3.5
    doc.setFillColor(n.selected?dark:'#ffffff');doc.setDrawColor(riskColor(n.risk_score));doc.setLineWidth(.3);doc.circle(x,py,r,'FD')
    doc.setFontSize(6);doc.setTextColor(n.selected?'#ffffff':riskColor(n.risk_score));doc.text(String(n.risk_score),x,py+1,{align:'center'})
    doc.setFontSize(6.5);doc.setTextColor(dark);doc.text(n.account.length>20?n.account.slice(0,18)+'..':n.account,x,py+r+3.5,{align:'center'})
  }
  y=oy+model.h*scale+19
  text('Показано '+model.nodes.length+' из '+model.total+' счетов. Полная история переводов доступна в CSV.',8,muted,4)
  text('Низкий риск зелёный, средний охра, высокий терракотовый.',8,muted,4)
  text('Граф показывает связи из загруженного файла. Роль счёта это предположение о движении денег.',8,muted)
  const pages=doc.getNumberOfPages()
  for(let i=1;i<=pages;i++){
    doc.setPage(i);doc.setDrawColor(lineColor);doc.line(17,283,193,283);doc.setFontSize(7);doc.setTextColor(muted);doc.text('TRACE Lite, черновик для аналитика',17,289);doc.text(i+' / '+pages,193,289,{align:'right'})
  }
  return {bytes:doc.output('arraybuffer'),pages}
}
const api={build}
if(typeof module==='object'&&module.exports)module.exports=api
else root.TracePDF=api
})(typeof window==='object'?window:globalThis)
