'use strict'
// Связь страницы с анализом. Демо-файл посчитан заранее (папка demo/) и не ждёт Python. Свой файл
// считает Python в отдельном потоке (analyze.js); поток держит файл открытым и отвечает на вопросы
// о нём: подробности дела, первый сигнал, ответы о счёте, крипто-файл.
const LIBRARIES='Загружаем библиотеки анализа. При первом запуске потребуется около 22 МБ.'
const engine={worker:null,jobs:new Map(),next:0,holds:null,file:null}

function send(kind,key,onProgress){
  if(!engine.worker){
    engine.worker=new Worker('analyze.js')
    engine.worker.onerror=()=>stopEngine('Браузер не смог запустить модуль анализа.')
    engine.worker.onmessage=({data})=>{
      const job=engine.jobs.get(data.id)
      if(data.progress)return job.onProgress?.(data.progress)
      engine.jobs.delete(data.id)
      if(data.error)job.reject(Error(data.error))
      else job.resolve(data.result)
    }
  }
  return new Promise((resolve,reject)=>{
    engine.jobs.set(++engine.next,{resolve,reject,onProgress})
    engine.worker.postMessage({id:engine.next,kind,key})
  })
}
function stopEngine(reason='Расчёт остановлен.'){
  engine.worker?.terminate();engine.worker=engine.holds=null
  for(const job of engine.jobs.values())job.reject(Error(reason))
  engine.jobs.clear()
}
// Непригодный файл возвращает {error}, и открытым остаётся прежний.
async function openFile(name,bytes,onProgress){
  if(engine.jobs.size)stopEngine()
  onProgress(engine.worker?'Проверяем строки и рассчитываем риск…':LIBRARIES)
  const data=await send('file',bytes,onProgress)
  if(data.error)return data
  engine.file=engine.holds={name,bytes,known:new Map()}
  return data
}
function openDemo(){engine.file={name:'transactions.csv',demo:{},known:new Map()}}
async function fetchFile(path,as='json'){
  const r=await fetch(path).catch(()=>{throw Error('Нет связи с сайтом: не удалось загрузить '+path+'. Проверьте интернет и повторите.')})
  if(!r.ok)throw Error('Не удалось загрузить '+path+'.')
  return r[as]()
}
// Ответ на вопрос об открытом файле. Повторный вопрос не пересчитывается.
function ask(kind,key='',onProgress){
  const file=engine.file,name=kind+' '+key
  if(!file.known.has(name))file.known.set(name,answerFor(file,kind,key,onProgress).catch(error=>{
    file.known.delete(name);throw error
  }))
  return file.known.get(name)
}
async function answerFor(file,kind,key,onProgress){
  if(!file.demo)return askPython(file,kind,key,onProgress)
  file.demo[kind]??=fetchFile('demo/'+kind+'.json').catch(error=>{delete file.demo[kind];throw error})
  return (await file.demo[kind])[key]
}
// Поток мог быть остановлен отменой или ещё не запускался для демо-файла: тогда файл открывается заново.
async function askPython(file,kind,key,onProgress){
  if(engine.holds!==file){
    onProgress?.(LIBRARIES)
    file.bytes??=await fetchFile(file.name,'arrayBuffer')
    engine.holds=file // сразу: следующий вопрос встанет в очередь, а не откроет файл ещё раз
    await send('file',file.bytes,onProgress).catch(error=>{engine.holds=null;throw error})
  }
  return send(kind,key,onProgress)
}
