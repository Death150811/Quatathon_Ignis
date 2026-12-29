"""Немного CSS поверх темы: ширина страницы, русские подписи загрузчика, свои блоки."""

CSS = """
[data-testid="stMainBlockContainer"] { max-width: 1360px; padding-top: 4rem; }
@media (min-width: 900px) { [data-testid="stMainBlockContainer"] { padding-inline: 1.6rem; } }
[data-testid="stHeaderActionElements"] { display: none; } /* значок-ссылка у заголовков */
[data-testid="stMetricValue"] { font-variant-numeric: tabular-nums; }
[data-testid="stMetricLabel"] p { font-size: 1rem; }
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p { color: #5f646a; }
[data-testid="stCaptionContainer"] { opacity: 1; }
[data-testid="stCaptionContainer"] p { font-size: .94rem; opacity: 1; }
[data-testid="stMain"] code { color: #292e33; background: #f5f7f8; font-size: 14px; }
h1, h2, h3 { text-wrap: balance; }
[data-testid="stVerticalBlock"] { gap: .8rem; }

/* Загрузчик файлов Streamlit подписан по-английски */
[data-testid="stFileUploaderDropzone"] button p { font-size: 0; }
[data-testid="stFileUploaderDropzone"] button p::after {
  content: "Выбрать файл"; font-size: .875rem; }
[data-testid="stFileUploaderDropzoneInstructions"] { display: none; }

/* Тёмная полоса сверху и светлое меню, как на сайте. Прямые углы, тонкие рамки, плотные строки. */
[data-testid="stHeader"] { height: 3rem; min-height: 3rem; background: #101820; color: #fff; }
[data-testid="stHeader"] button, [data-testid="stHeader"] [data-testid="stIconMaterial"],
[data-testid="stSidebarHeader"] [data-testid="stIconMaterial"] { color: #d3d5d8; }
[data-testid="stSidebarContent"] { background: linear-gradient(#101820 3rem, #fff 3rem); }
[data-testid="stSidebarHeader"] { position: sticky; top: 0; z-index: 2; height: 3rem;
  margin: 0 0 .5rem; padding: 0; background: #101820; }
[data-testid="stSidebar"] [data-testid="stSidebarLogo"] { height: 1.7rem; }
[data-testid="stSidebar"] { border-right: 1px solid #d3d5d8; }
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p,
[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p { color: #5f646a; }
[data-testid="stSidebarNav"] a { margin: 0; padding: .28rem .7rem; border-radius: 0;
  border-left: 3px solid transparent; }
[data-testid="stSidebarNav"] a[aria-current="page"] {
  border-left-color: #005ea6; background: #eaf6ff; }
.st-key-kpis { border: 1px solid #d3d5d8; }
.st-key-kpis [data-testid="stHorizontalBlock"] { gap: 0; }
.st-key-kpis [data-testid="stMetric"] { padding: 0; border: 0; border-radius: 0; }
.st-key-kpis [data-testid="stMetric"] > div { padding: .5rem .9rem; }
.st-key-kpis [data-testid="stColumn"] + [data-testid="stColumn"] {
  border-left: 1px solid #d3d5d8; }
.st-key-kpis [data-testid="stColumn"]:nth-child(2) [data-testid="stMetricValue"] {
  color: #ba1729; }
.st-key-hurry { padding: .6rem .9rem; border: 1px solid #d3d5d8; border-left: 3px solid #005ea6;
  background: #f5f7f8; }
.tl-hurry { margin: 0; }
.tl-hurry strong { margin-right: .5em; color: #101820; font-size: 1.25rem; font-weight: 600; }
[data-testid="stMain"] [data-testid="stButtonGroup"] button { border-radius: 2px; }
.tl-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.tl-chips span { padding: 1px 8px; border: 1px solid #005ea6; border-radius: 2px;
  background: #eaf6ff; color: #101820; }
.tl-chips .tl-odd { border-color: #c75300; background: #ffecd9; color: #9e4200; }

[data-testid="stMetricLabel"] p { white-space: normal; line-height: 1.25; }

/* Очередь дел и оценки */
.tl-case { display: grid; grid-template-columns: 60px 1fr; gap: 14px; align-items: center; }
.tl-case img { width: 60px; height: 37px; }
.tl-case h4 { margin: 0; padding: 0; font-size: 1rem; font-weight: 600; }
.tl-case p { margin: 0; }
.tl-muted { color: #5f646a; }
.tl-score { display: inline-block; min-width: 2.6em; padding: 0 .45em; border-radius: 2px;
  font-weight: 600; text-align: center; font-variant-numeric: tabular-nums; }
.tl-high { background: #ffecea; color: #ba1729; }
.tl-mid { background: #ffecd9; color: #9e4200; }
.tl-low { background: #e6e9eb; color: #4c5157; }
.tl-head { display: flex; flex-wrap: wrap; align-items: center; gap: .4em .7em; margin: 0; }
.tl-head strong { font-size: 1.15rem; }

.tl-facts { display: grid; grid-template-columns: minmax(180px, 24%) minmax(200px, 22%) 1fr;
  border-top: 1px solid #d3d5d8; }
.tl-table { width: 100%; border-collapse: collapse; }
.tl-table th { text-align: left; font-weight: 600; color: #5f646a; background: #f5f7f8; }
.tl-table th, .tl-table td { padding: .3rem .7rem; border: 0; border-bottom: 1px solid #d3d5d8;
  vertical-align: top; }
.tl-table .num { text-align: right; font-variant-numeric: tabular-nums; }
.tl-sum th[scope="row"] { font-weight: 400; color: #292e33; background: none; white-space: nowrap; }
.tl-sum th, .tl-sum td { padding-inline: .5rem; }
.tl-sum .num, .tl-sum th { white-space: nowrap; }
.tl-sum .bar { width: 99%; vertical-align: middle; } /* всё, что осталось от чисел */
.tl-sum i { display: block; height: 10px; min-width: 2px; background: #91959a; }
.tl-rows { display: grid; grid-template-columns: auto 1fr; gap: .25rem 1rem;
  margin: 0; padding: 0 !important; } /* Streamlit сдвигает dl на 32 px */
.tl-rows dt { margin: 0; max-width: 8.5em; color: #5f646a; } .tl-rows dd { margin: 0; }
.tl-pair { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin: 0;
  padding: 0 !important; }
.tl-pair dt { margin: 0; color: #5f646a; }
.tl-pair dd { margin: 0; font-size: 1.2rem; font-weight: 600;
  font-variant-numeric: tabular-nums; white-space: nowrap; }
.tl-facts > * { margin: 0; padding: .6rem 1rem .6rem 0; border-bottom: 1px solid #d3d5d8; }

/* Телефон: колонки идут друг под другом без больших пустот, полоски уступают место числам */
@media (max-width: 640px) {
  [data-testid="stHorizontalBlock"] { gap: 1rem; }
  .st-key-kpis [data-testid="stColumn"] + [data-testid="stColumn"] { border-left: 0;
    border-top: 1px solid #d3d5d8; }
  .tl-facts { grid-template-columns: 1fr; }
  .tl-facts > * { padding: 0; border: 0; } .tl-facts > strong { padding-top: .7rem; }
  .tl-facts > p { padding-bottom: .7rem; border-bottom: 1px solid #d3d5d8; }
  .tl-table th, .tl-table td { padding: .5rem .35rem; }
  .tl-sum th, .tl-sum td { padding-inline: .22rem; }
  .tl-sum .bar { display: none; }
  .tl-sum thead th:first-child { white-space: normal; }
  .st-key-wide_chain, .st-key-wide_group, .st-key-wide_crypto { overflow-x: auto; }
  .st-key-wide_chain > *, .st-key-wide_group > *, .st-key-wide_crypto > * { min-width: 760px; }
  .st-key-wide_chain::before, .st-key-wide_group::before, .st-key-wide_crypto::before {
    content: "Рисунок шире экрана: сдвиньте его вбок."; position: sticky; left: 0;
    width: max-content; font-size: .875rem; color: #5f646a; }
  .tl-stack thead { display: none; }
  .tl-stack tr { display: block; padding: .6rem 0; border-bottom: 1px solid #d3d5d8; }
  .tl-stack td { display: flex; gap: 1rem; justify-content: space-between; padding: .15rem 0;
    border: 0; text-align: right; }
  .tl-stack td::before { content: attr(data-name); flex-shrink: 0; color: #5f646a; }
  .tl-stack td:first-child { font-weight: 700; } .tl-stack td:first-child::before { content: none; }
}

/* Как сложилась оценка */
.tl-build { display: grid; grid-template-columns: minmax(150px, 34%) 1fr 48px; gap: 7px 12px;
  align-items: center; margin: 0; }
.tl-track { position: relative; height: 14px; background: #e6e9eb; }
.tl-track i { position: absolute; inset-block: 0; background: #005ea6;
  transform-origin: left; animation: tl-grow 520ms cubic-bezier(.2, .7, .2, 1) backwards; }
.tl-track b { position: absolute; inset-block: 0; left: 0; background: #9abdf5; }
.tl-track u { position: absolute; inset-block: -4px; width: 2px; background: #ba1729; }
.tl-plus { font-weight: 600; font-variant-numeric: tabular-nums; text-align: right; }
@keyframes tl-grow { from { transform: scaleX(0); } }
@media (prefers-reduced-motion: reduce) { .tl-track i { animation: none; } }
"""
