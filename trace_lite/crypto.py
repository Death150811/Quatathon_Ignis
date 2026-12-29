"""Связи банковских счетов и крипто-кошельков по второму CSV.

При покупке криптовалюты у человека деньги идут банковским переводом, а крипта —
на кошелёк, и обычно с разницей в минуты и на ту же сумму. Мы ищем такие пары.
Это догадка по времени и сумме, а не доказательство, поэтому у каждой связи есть
оценка того, насколько легко она могла получиться случайно.

Работаем только с загруженным файлом: ни к какой блокчейн-сети не подключаемся.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from math import prod

import pandas as pd

from .engine import Analysis
from .loader import DataError, clean_names, parse_numbers, parse_timestamps, read_table

WINDOW = timedelta(minutes=30)  # между переводом денег и переводом крипты
TOLERANCE = 0.015  # расхождение сумм: комиссия и курс
MAX_ROWS = 50_000

HIGH_CONFIDENCE, MEDIUM_CONFIDENCE, LOW_CONFIDENCE = "высокая", "средняя", "низкая"
PAID = "платил деньгами — крипта пришла на этот кошелёк"
RECEIVED = "получил деньги — крипта ушла с этого кошелька"

# «Отщипывание»: почти всё идёт дальше одним переводом, малая часть отделяется.
PEEL_WINDOW = timedelta(hours=24)
PEEL_MAIN = 0.7
PEEL_STEPS = 3

COLUMN_NAMES = {
    "timestamp": ("timestamp", "time", "datetime"),
    "wallet_from": ("wallet_from", "from"),
    "wallet_to": ("wallet_to", "wallet", "to"),
    "amount_kzt": ("amount_kzt", "amount_tenge", "amount"),
}


@dataclass(frozen=True)
class CryptoData:
    transfers: pd.DataFrame  # id, timestamp, wallet_from, wallet_to, amount_kzt
    warnings: list[str]


@dataclass(frozen=True)
class Match:
    crypto_id: str
    tid: str
    minutes: float  # время крипты минус время банковского перевода
    bank_amount: float
    crypto_amount: float
    chance: float  # сколько таких совпадений ожидается случайно
    candidates: int  # сколько банковских операций подошло к этому переводу


@dataclass(frozen=True)
class Link:
    account: str
    wallet: str
    side: str  # PAID или RECEIVED
    matches: tuple[Match, ...]
    chance: float
    confidence: str


@dataclass(frozen=True)
class PeelChain:
    wallets: tuple[str, ...]
    ids: tuple[str, ...]
    start: float
    end: float

    @property
    def peeled(self) -> float:
        return self.start - self.end


def load_crypto(source) -> CryptoData:
    """Читает CSV с переводами крипты. Суммы — в тенге."""
    table = read_table(source)
    overflow = table.attrs.get("overflow", [])
    renamed = {}
    for column, names in COLUMN_NAMES.items():
        found = next((n for n in names if n in table.columns), None)
        if found:
            renamed[found] = column
    table = table.rename(columns=renamed)
    missing = [c for c in ("timestamp", "amount_kzt") if c not in table.columns]
    if "wallet_to" not in table.columns:
        missing.append("wallet_to (или wallet)")
    if missing:
        raise DataError("В крипто-файле не хватает колонок: " + ", ".join(missing)
                        + ". Нужны: timestamp, wallet_from, wallet_to, amount_kzt.")
    if not len(table):
        raise DataError("В крипто-файле есть только заголовок.")
    if len(table) > MAX_ROWS:
        raise DataError(f"Слишком большой крипто-файл: максимум {MAX_ROWS:,} строк.")

    if "wallet_from" not in table.columns:
        table["wallet_from"] = ""
    ids = (table["tx_id"].str.strip() if "tx_id" in table.columns
           else pd.Series("", index=table.index))
    ids = clean_names(ids)[0]
    ids = ids.where(ids != "", pd.Series([f"C{i:05d}" for i in range(1, len(table) + 1)],
                                         index=table.index))
    again = ids.groupby(ids).cumcount()  # у одной транзакции может быть несколько получателей
    ids = ids.where(again == 0, ids + "-" + (again + 1).astype(str))
    transfers = pd.DataFrame({
        "id": ids,
        "timestamp": parse_timestamps(table["timestamp"]),
        "wallet_from": clean_names(table["wallet_from"].str.strip())[0],
        "wallet_to": clean_names(table["wallet_to"].str.strip())[0],
        "amount_kzt": parse_numbers(table["amount_kzt"]),
    })
    good = (transfers["timestamp"].notna() & (transfers["amount_kzt"] > 0)
            & (transfers["wallet_to"] != "") & ~transfers.index.isin(overflow))
    if not good.any():
        raise DataError("В крипто-файле нет ни одной строки с датой, кошельком и суммой.")
    warnings = []
    if (~good).any():
        warnings.append(f"Пропущено строк крипто-файла с ошибками: {int((~good).sum())}.")
    transfers = transfers[good].sort_values(["timestamp", "id"]).reset_index(drop=True)
    return CryptoData(transfers, warnings)


def find_matches(analysis: Analysis, crypto: CryptoData) -> list[Match]:
    """Для каждого перевода крипты — ближайший по времени банковский перевод той же суммы."""
    bank = analysis.transactions.sort_values("timestamp").reset_index(drop=True)
    times, amounts = bank["timestamp"], bank["amount"]
    span = max((times.iloc[-1] - times.iloc[0]) / timedelta(days=1), 1.0)
    share = 2 * (WINDOW / timedelta(days=1)) / span  # доля всего периода в одном окне

    matches = []
    for row in crypto.transfers.itertuples():
        same_amount = (amounts - row.amount_kzt).abs() <= TOLERANCE * amounts
        near = same_amount & (times >= row.timestamp - WINDOW) & (times <= row.timestamp + WINDOW)
        if not near.any():
            continue
        found = bank[near]
        closest = found.loc[(found["timestamp"] - row.timestamp).abs().idxmin()]
        matches.append(Match(
            crypto_id=row.id, tid=closest["transaction_id"],
            minutes=(row.timestamp - closest["timestamp"]) / timedelta(minutes=1),
            bank_amount=float(closest["amount"]), crypto_amount=float(row.amount_kzt),
            chance=min(1.0, int(same_amount.sum()) * share), candidates=int(near.sum())))
    return matches


def _confidence(matches: list[Match], chance: float) -> str:
    # Несколько переводов крипты рядом с одной банковской операцией — одно совпадение, а не три.
    pairs = len({m.tid for m in matches})
    ambiguous = pairs < len(matches) or any(m.candidates > 1 for m in matches)
    if pairs >= 2 and chance < 0.01 and not ambiguous:
        return HIGH_CONFIDENCE
    if chance < (0.1 if pairs >= 2 else 0.02):
        return MEDIUM_CONFIDENCE
    return LOW_CONFIDENCE


def find_links(analysis: Analysis, crypto: CryptoData) -> list[Link]:
    """Связи «счёт — кошелёк», от самых надёжных к слабым."""
    bank = analysis.transactions.set_index("transaction_id")
    transfers = crypto.transfers.set_index("id")
    found: dict[tuple[str, str, str], list[Match]] = {}
    for match in find_matches(analysis, crypto):
        operation, transfer = bank.loc[match.tid], transfers.loc[match.crypto_id]
        for account, wallet, side in (
                (operation["sender_account"], transfer["wallet_to"], PAID),
                (operation["receiver_account"], transfer["wallet_from"], RECEIVED)):
            if wallet:
                found.setdefault((account, wallet, side), []).append(match)

    links = []
    for (account, wallet, side), matches in found.items():
        chance = prod({m.tid: m.chance for m in matches}.values())
        links.append(Link(account, wallet, side, tuple(matches), chance,
                          _confidence(matches, chance)))
    order = {HIGH_CONFIDENCE: 0, MEDIUM_CONFIDENCE: 1, LOW_CONFIDENCE: 2}
    risk = dict(zip(analysis.accounts["account"], analysis.accounts["risk_score"]))
    return sorted(links, key=lambda x: (order[x.confidence], -risk.get(x.account, 0),
                                        x.chance, x.account, x.wallet))


def find_peel_chains(crypto: CryptoData) -> list[PeelChain]:
    """Цепочки, где крупный остаток идёт с кошелька на кошелёк, а мелочь отделяется."""
    rows = list(crypto.transfers.itertuples())
    sent: dict[str, list] = {}
    for row in rows:
        if row.wallet_from:
            sent.setdefault(row.wallet_from, []).append(row)

    def step(arrival) -> object | None:
        """Следующий крупный перевод с кошелька, если от суммы отделили часть."""
        later = [r for r in sent.get(arrival.wallet_to, [])
                 if arrival.timestamp <= r.timestamp <= arrival.timestamp + PEEL_WINDOW]
        main = max(later, key=lambda r: r.amount_kzt, default=None)
        total = sum(r.amount_kzt for r in later)
        if (main is None or len(later) < 2 or total > arrival.amount_kzt * (1 + TOLERANCE)
                or main.amount_kzt < PEEL_MAIN * arrival.amount_kzt):
            return None
        return main

    chains, used = [], set()
    for row in rows:
        if row.id in used:
            continue
        path = [row]
        while (following := step(path[-1])) is not None and following.wallet_to not in {
                r.wallet_to for r in path}:
            path.append(following)
        if len(path) > PEEL_STEPS:
            used.update(r.id for r in path)
            chains.append(PeelChain(tuple(r.wallet_to for r in path),
                                    tuple(r.id for r in path),
                                    float(path[0].amount_kzt), float(path[-1].amount_kzt)))
    return chains
