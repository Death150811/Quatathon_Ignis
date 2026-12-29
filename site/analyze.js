// Python работает в этом потоке, пока открыт файл: разбирает CSV, а потом отвечает на вопросы
// страницы о нём (site/python/bridge.py). Операции не покидают браузер.
let bridge
async function start() {
  // Python на Windows иногда отдаёт .js как обычный текст, и importScripts такой файл не берёт.
  for (const name of ['pyodide.js','pyodide.asm.js']) {
    const code = await fetch('./runtime/'+name).then(r => { if(!r.ok) throw Error(r.status); return r.text() })
    importScripts(URL.createObjectURL(new Blob([code],{type:'text/javascript'})))
  }
  const py = await loadPyodide({ indexURL:new URL('./runtime/', self.location.href).href })
  const [,archive] = await Promise.all([
    py.loadPackage('pandas'),
    fetch('./engine.zip').then(r => { if(!r.ok) throw Error(r.status); return r.arrayBuffer() })
  ])
  py.unpackArchive(archive,'zip')
  const module = py.pyimport('bridge')
  // Файл Python читает с диска в памяти, остальное передаётся как есть.
  const file = (path, bytes) => { py.FS.writeFile(path, new Uint8Array(bytes)); return path }
  return (kind, key) => kind === 'file' ? module.calculate(file('/input.csv', key))
    : module.ask(kind, key instanceof ArrayBuffer ? file('/question.csv', key) : key)
}
self.onmessage = async ({data:{id, kind, key}}) => {
  try {
    const call = await (bridge ??= start())
    if(kind === 'file') self.postMessage({id, progress:'Проверяем строки и рассчитываем риск…'})
    self.postMessage({id, result:JSON.parse(call(kind, key))})
  } catch(e) {
    console.error(e)
    self.postMessage({id, error:'Не удалось запустить анализ. Проверьте подключение и формат файла, затем повторите попытку.'})
  }
}
