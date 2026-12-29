# TRACE Lite в браузере

Версия сайта, которой не нужны установка и сервер: Python с правилами TRACE Lite запускается
прямо в браузере. Загруженный CSV не покидает компьютер.

## Открыть на своём компьютере

```
python -m http.server 8765 --directory site
```

Затем откройте http://localhost:8765. Двойной щелчок по `index.html` не подойдёт: браузеру нужен
HTTP-сервер, чтобы загрузить демоданные и модуль анализа.

## Опубликовать

GitHub Pages: Settings → Pages → Deploy from a branch → `main`, папка `/ (root)`. Адрес сайта
откроется на `https://ваш-ник.github.io/имя-репозитория/`. Подойдёт и любой другой статический хостинг с HTTPS.

## Что где лежит

| файл | что делает |
|---|---|
| `app.js` | разделы, таблицы, граф и действия кнопок |
| `cases.js` | «Дела»: очередь, рабочий стол дела, лента денег, вопросы о счёте |
| `forecast.js` | «Прогноз»: сколько времени на звонок и проверка прогноза |
| `helper.js`, `command.js` | «Помощник»: строка вопроса и разбор вопроса по словарю |
| `data.js` | «Данные»: числа о файле, сводки, подписи всех восьми колонок |
| `crypto.js` | «Крипто»: связи счетов с кошельками из второго файла |
| `method.js` | «Методология», проверка качества, качество по разметке, заставка |
| `engine.js`, `analyze.js` | связь страницы с Python и поток, в котором он работает |
| `graph-core.js` | расположение узлов графа |
| `site.css` | оформление |
| `palette.css`, `icons.js`, `SourceSans3.woff2` | цвета Salt (J.P. Morgan), значки Adobe Spectrum, шрифт |
| `pdf-report.js`, `pdf-font.js`, `jspdf.umd.min.js` | справка по счёту в PDF |
| `python/bridge.py` | вызывает `trace_lite` и отдаёт странице готовые числа и фразы |
| `motion/` | лента денег и заставка: код из `ui/motion/`, цвета сайта |
| `engine.zip` | модули из `trace_lite/`, `site/python/` и библиотека NetworkX |
| `runtime/` | Pyodide: Python 3.13, NumPy 2.2.5, pandas 2.3.3 |
| `demo.json` | готовый анализ демо-файла, чтобы первая страница открывалась сразу |
| `demo/` | дела, первый сигнал, ответы и крипто-связи демо-файла, загружаются по мере надобности |
| `content.json` | рисунки схем, тексты и цифры для «Методологии» из `reports/` |
| `labelled_demo_synthetic.csv` | учебный файл с придуманной разметкой, копия из `data/` |
| `crypto_demo_synthetic.csv` | учебный крипто-файл, копия из `data/` |
| `test_transactions.csv` | 258 вымышленных операций для проверки загрузки |

## Как это считается

Для демо-файла всё посчитано заранее, поэтому сайт открывается без ожидания. Со своим файлом
страница один раз загружает Python (около 22 МБ, дальше он берётся из кэша браузера). Поток с
Python остаётся открытым: он отвечает на вопросы о деле и счёте и ищет связи с кошельками. Если новый
файл не подошёл, на странице остаются прежний файл и отметки.

`engine.zip`, `demo.json`, `demo/`, `content.json`, `motion/` и копии примеров собирает команда
`python scripts/build_site.py`. Запускайте её после изменения правил, `ui/motion/` или `reports/`. Тесты
в `tests/test_site.py` сверяют с движком оценки, дела, ленты, прогноз, ответы и сводки сайта, а ещё проверяют,
что архив и копии свежие.

## Чужие компоненты

Pyodide (MPL-2.0, `runtime/pyodide-license.txt`), стандартная библиотека Python (PSF,
`runtime/python-license.txt`), NetworkX (BSD, текст в `engine.zip`: `networkx/LICENSE.txt`), NumPy,
pandas, python-dateutil (BSD, Apache-2.0), six, pytz (MIT): их тексты лежат внутри файлов `.whl`;
jsPDF (MIT, `jspdf-license.txt`), цвета Salt Design System (JPMorgan Chase & Co.) и
значки Adobe Spectrum (Apache-2.0,
`../licenses/apache-2.0.txt`), шрифты Source Sans 3 (SIL OFL 1.1,
`../licenses/source-sans-3-ofl.txt`) и DejaVu Sans (`LICENSE_DEJAVU`).
