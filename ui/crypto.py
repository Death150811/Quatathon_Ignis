"""Крипто: второй CSV с переводами кошельков и его связи с банковскими счетами."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from trace_lite import Analysis, DataError, figures
from trace_lite.context import money
from trace_lite.crypto import (LOW_CONFIDENCE, TOLERANCE, WINDOW, CryptoData, Link,
                               find_links, find_peel_chains, load_crypto)

from .common import account_levels, empty_uploader, go_to, show_table, uploader_key

DEMO = Path(__file__).resolve().parent.parent / "data" / "crypto_demo_synthetic.csv"
PLOTLY = {"displayModeBar": False}


@st.cache_data(max_entries=4, show_spinner="Сопоставляю переводы")
def analyse_crypto(data_key: str, content: bytes, _analysis: Analysis
                   ) -> tuple[CryptoData, list[Link]]:
    crypto = load_crypto(content)
    return crypto, find_links(_analysis, crypto)


def linked_wallets(analysis: Analysis, accounts) -> list[Link]:
    """Надёжные связи перечисленных счетов, если крипто-файл загружен."""
    content = st.session_state.get("crypto")
    if not content:
        return []
    try:
        links = analyse_crypto(st.session_state["data_key"], content, analysis)[1]
    except DataError:
        return []
    return [x for x in links if x.account in set(accounts) and x.confidence != LOW_CONFIDENCE]


def wallet_note(analysis: Analysis, accounts) -> None:
    """Строка на экранах дела и счёта."""
    links = linked_wallets(analysis, accounts)
    if not links:
        return
    pairs = ", ".join(f"{x.account} и {x.wallet} ({x.confidence})" for x in links[:4])
    demo = " Кошельки из учебного файла." if st.session_state.get("crypto_demo") else ""
    st.info(f"Возможные связи с крипто-кошельками: {pairs}.{demo}", icon=":material/link:")


def _on_upload() -> None:
    uploaded = st.session_state.get(uploader_key("crypto_upload"))
    if uploaded is not None:
        st.session_state.update(crypto=uploaded.getvalue(), crypto_demo=False)


def _open_demo() -> None:
    st.session_state.update(crypto=DEMO.read_bytes(), crypto_demo=True)
    empty_uploader("crypto_upload")


def _match_lines(analysis: Analysis, crypto: CryptoData, link: Link) -> list[str]:
    bank = analysis.transactions.set_index("transaction_id")
    transfers = crypto.transfers.set_index("id")
    lines = []
    for match in link.matches:
        operation, transfer = bank.loc[match.tid], transfers.loc[match.crypto_id]
        later = "через" if match.minutes >= 0 else "за"
        order = "" if match.minutes >= 0 else " до этого"
        lines.append(
            f"{match.tid}: {operation['timestamp']:%d.%m %H:%M} {operation['sender_account']} > "
            f"{operation['receiver_account']}, {money(match.bank_amount)}; {later} "
            f"{abs(match.minutes):.0f} мин{order} крипта на {money(match.crypto_amount)}: "
            f"{transfer['wallet_from'] or 'не указан'} > {transfer['wallet_to']} "
            f"({match.crypto_id})")
    return lines


def render(analysis: Analysis) -> None:
    minutes = int(WINDOW.total_seconds() // 60)
    spread = str(100 * TOLERANCE).replace(".", ",")
    st.write(f"Загрузите второй CSV с переводами крипты. Ищем банковские переводы той же суммы "
             f"(разница до {spread}%) в пределах {minutes} минут. Так выглядит покупка или продажа "
             "крипты у человека.")
    st.caption("Колонки: `timestamp, wallet_from, wallet_to, amount_kzt` (сумма в тенге). Только "
               "учебные или тестовые данные; к блокчейну приложение не подключается.")
    left, right = st.columns([3, 2], vertical_alignment="bottom")
    left.file_uploader("CSV с крипто-переводами", type=["csv"],
                       key=uploader_key("crypto_upload"), on_change=_on_upload)
    if DEMO.is_file():
        right.button("Открыть учебный крипто-файл", on_click=_open_demo, width="stretch")

    content = st.session_state.get("crypto")
    if not content:
        st.info("Файл ещё не выбран. Учебный файл подходит к демо-операциям.")
        return
    if st.session_state.get("crypto_demo"):
        st.warning("Учебный пример: эти крипто-переводы выдуманы командой и нарочно подогнаны "
                   "под операции демо-файла, чтобы показать работу модуля. Это не результат "
                   "анализа настоящих данных.", icon=":material/science:")
    try:
        crypto, links = analyse_crypto(st.session_state["data_key"], content, analysis)
    except DataError as error:
        st.error(f"Крипто-файл не загружен. {error}")
        return
    for warning in crypto.warnings:
        st.warning(warning)

    reliable = [x for x in links if x.confidence != LOW_CONFIDENCE]
    wallets = set(crypto.transfers["wallet_from"]) | set(crypto.transfers["wallet_to"])
    cells = st.columns(3)
    cells[0].metric("Переводов крипты", len(crypto.transfers), border=True)
    cells[1].metric("Кошельков", len(wallets - {""}), border=True)
    cells[2].metric("Связей со счетами", len(reliable), border=True,
                    help="Связи высокой и средней надёжности.")
    if not links:
        st.info("Ни один перевод крипты не совпал по времени и сумме с банковским.")
    if reliable:
        with st.container(key="wide_crypto"):
            st.plotly_chart(figures.crypto_figure(reliable, crypto.transfers,
                                                  account_levels(analysis)),
                            width="stretch", config=PLOTLY)
        st.caption("Пунктир соединяет счёт и кошелёк, если совпали время и сумма. Стрелка "
                   "показывает перевод крипты. Цвет счёта зависит от риска.")

    if links:
        risk = dict(zip(analysis.accounts["account"], analysis.accounts["risk_score"]))
        st.subheader("Связи")
        show_table(pd.DataFrame([{
            "Счёт": x.account, "Риск счёта": int(risk.get(x.account, 0)), "Кошелёк": x.wallet,
            "Что произошло": x.side, "Совпадений": len(x.matches), "Надёжность": x.confidence,
            "Случайно ожидается": ("< 0,001" if x.chance < 0.001
                                   else f"{x.chance:.3f}".replace(".", ",")),
        } for x in links]))
        st.caption("В столбце «Случайно ожидается» видно, сколько таких совпадений получилось бы "
                   "само собой: чем меньше, тем надёжнее. Для высокой надёжности нужно не меньше "
                   "двух совпадений, но и тогда кошелёк надо подтвердить запросом.")
        number = st.selectbox(
            "Разобрать связь", range(len(links)), key="crypto_link",
            format_func=lambda i: f"{links[i].account}, {links[i].wallet} ({links[i].confidence})")
        link = links[min(number or 0, len(links) - 1)]
        st.markdown("\n".join(f"- {line}" for line in _match_lines(analysis, crypto, link)))
        st.button(f"Открыть счёт {link.account}", on_click=go_to, args=("Счета",),
                  kwargs={"selected_account": link.account})

    chains = find_peel_chains(crypto)
    if chains:
        st.subheader("Крупный остаток переходит с кошелька на кошелёк")
        st.caption("На каждом шаге отделяют малую часть, а почти всё идёт дальше. Так "
                   "запутывают след.")
        for chain in chains[:5]:
            st.markdown(f"- {' > '.join(chain.wallets)}: было {money(chain.start)}, "
                        f"стало {money(chain.end)}, по пути отделено {money(chain.peeled)} "
                        f"({', '.join(chain.ids)})")
