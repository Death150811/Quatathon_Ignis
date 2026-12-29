"""Проверка на новых данных: синтетические файлы с заранее известными схемами.

Это НЕ данные организаторов и не оценка точности на скрытой разметке жюри. Скрипт
генерирует вымышленные переводы (обычная жизнь, честные «похожие» случаи и мошеннические
схемы), прогоняет по ним тот же движок, что и интерфейс, и считает, сколько схем найдено
и сколько честных операций получили 70+. Схемы придуманы авторами правил, поэтому
результат следует считать оптимистичным.

Запуск:  python scripts/benchmark.py            (пишет reports/benchmark.md)
         python scripts/benchmark.py --seeds 3  (быстрее)
"""

from __future__ import annotations

import argparse
import random
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from trace_lite.engine import analyze  # noqa: E402
from trace_lite.scoring import HIGH, MEDIUM  # noqa: E402

CITIES = ["Актобе", "Астана", "Алматы", "Караганда", "Атырау", "Шымкент", "Уральск"]
CITY_W = [31, 24, 18, 9, 7, 6, 5]
FAR = {"Актобе": "Алматы", "Астана": "Шымкент", "Алматы": "Уральск", "Караганда": "Атырау",
       "Атырау": "Алматы", "Шымкент": "Астана", "Уральск": "Алматы"}
HOUR_W = [12, 3, 2, 13, 2, 5, 11, 16, 30, 43, 108, 65, 64, 69, 72, 62, 59, 74, 68, 74, 53, 54,
          29, 12]
START = datetime(2027, 3, 1)


class World:
    def __init__(self, seed, people=180, merchants=14, days=30, scale=1.0, tx_per_person=4.3):
        self.r = random.Random(seed)
        self.days, self.scale = days, scale
        self.rows, self.truth = [], {}
        self.n = 0
        self.people = []
        for i in range(people):
            self.people.append(self.new_person(
                age=self.r.randint(1, 45) if self.r.random() < 0.05 else self.r.randint(90, 2400)))
        self.merchants = [f"M{i:04d}" for i in range(merchants)]
        for p in self.people:
            p["contacts"] = self.r.sample([q for q in self.people if q is not p],
                                          min(6, len(self.people) - 1))
        self.tx_per_person = tx_per_person

    # --- primitives -----------------------------------------------------------
    def new_person(self, age, median=None):
        self.n += 1
        return {"id": f"A{self.n:05d}", "age": age,
                "med": median or 8000 * self.r.lognormvariate(0, 0.5),
                "city": self.r.choices(CITIES, CITY_W)[0], "contacts": []}

    def adult(self):
        return self.r.choice([p for p in self.people if p["age"] >= 200])

    def adults(self, k, exclude=()):
        pool = [p for p in self.people if p["age"] >= 200 and p not in exclude]
        return self.r.sample(pool, k)

    def mule(self, young=True):
        if young:
            return self.new_person(age=self.r.randint(3, 40))
        return self.new_person(age=self.r.randint(200, 2000))

    def when(self, day=None, hour=None):
        day = self.r.randrange(1, self.days - 4) if day is None else day
        hour = self.r.choices(range(24), HOUR_W)[0] if hour is None else hour
        return START + timedelta(days=day, hours=hour, minutes=self.r.randrange(60),
                                 seconds=self.r.randrange(60))

    def amt(self, median, sigma=0.7):
        v = median * self.r.lognormvariate(0, sigma)
        return max(1000, round(v / 10) * 10)

    def add(self, t, s, rcv, amount, channel=None, city=None, label=None):
        tid = f"T{len(self.rows):07d}"
        rid = rcv if isinstance(rcv, str) else rcv["id"]
        self.rows.append([tid, t, s["id"], rid, max(1.0, round(amount * self.scale, 2)),
                          channel or self.r.choices(["mobile", "card", "web", "atm"],
                                                    [50, 27, 16, 7])[0],
                          city or s["city"], s["age"] + (t - START).days])
        self.truth[tid] = label
        return tid

    # --- normal behaviour -----------------------------------------------------
    def normal(self):
        r = self.r
        for p in self.people:
            k = max(0, int(r.gauss(self.tx_per_person, 2)))
            for _ in range(k):
                t = self.when(day=r.randrange(self.days))
                if t.hour < 6:
                    self.add(t, p, r.choice(self.merchants), self.amt(3000, 0.4))
                elif r.random() < 0.45:
                    self.add(t, p, r.choice(self.merchants), self.amt(p["med"]))
                else:
                    q = r.choice(p["contacts"]) if r.random() < 0.8 else r.choice(self.people)
                    if q is not p:
                        self.add(t, p, q, self.amt(p["med"] * 1.2))

    def payroll(self, companies=2, employees=16):
        for _ in range(companies):
            co = self.new_person(age=self.r.randint(900, 3000))
            day = self.r.randrange(3, self.days - 3)
            t = self.when(day=day, hour=10)
            for q in self.adults(min(employees, len(self.people) // 2)):
                self.add(t + timedelta(minutes=self.r.randrange(55)), co, q,
                         self.amt(260000, 0.3), "web", label=None)

    def honest_traps(self):
        r = self.r
        for _ in range(3):  # car / flat at a merchant
            self.add(self.when(hour=r.randrange(10, 20)), self.adult(), r.choice(self.merchants),
                     r.choice([650000, 1800000, 4200000]), "web", label="H_big_merchant")
        for _ in range(3):  # private purchase / debt return
            a, b = self.adults(2)
            self.add(self.when(hour=r.randrange(10, 20)), a, b, self.amt(250000, 0.5),
                     label="H_big_p2p")
        # gift collection, identical small sums, not cashed out
        org, *payers = self.adults(12)
        day = r.randrange(2, self.days - 5)
        for q in payers[: r.randint(6, 11)]:
            self.add(self.when(day=day + r.randrange(2), hour=r.randrange(9, 21)), q, org, 5000,
                     "mobile", label="H_gift")
        # friends chip in, organiser pays a shop
        org, *payers = self.adults(8)
        day = r.randrange(2, self.days - 5)
        t0 = self.when(day=day, hour=12)
        total = 0
        for i, q in enumerate(payers[: r.randint(4, 6)]):
            a = self.amt(15000, 0.25)
            total += a
            self.add(t0 + timedelta(minutes=20 * i), q, org, a, "mobile", label="H_chipin")
        self.add(t0 + timedelta(hours=4), org, r.choice(self.merchants), total * 0.97, "card",
                 label="H_chipin_pay")
        # parent sends money, child forwards rent to landlord the same hour
        a, b, c = self.adults(3)
        x = self.amt(150000, 0.3)
        t0 = self.when(hour=r.randrange(9, 19))
        self.add(t0, a, b, x, "mobile", label="H_family")
        self.add(t0 + timedelta(minutes=r.randint(5, 50)), b, c, x * r.uniform(0.9, 1.0), "mobile",
                 label="H_family")
        # monthly rent / loan: same big sum to the same person
        a, b = self.adults(2)
        x = self.amt(120000, 0.2)
        d = r.randrange(1, 6)
        for k in range(0, self.days - d, 7):
            self.add(self.when(day=d + k, hour=11), a, b, x, label="H_rent")
        # honest trip to another city (a day apart from home operations)
        a = self.adult()
        d = r.randrange(3, self.days - 6)
        for k in range(3):
            self.add(self.when(day=d + 1 + k, hour=r.randrange(10, 20)), a,
                     r.choice(self.merchants), self.amt(a["med"]), "card", city=FAR[a["city"]],
                     label="H_trip")

    def everyday_lookalikes(self):
        """Честные ситуации, на которых раньше ошибались правила: нашла команда проверки."""
        r = self.r
        # репетитор: одни и те же ученики платят каждую неделю, деньги уходят домой
        tutor, home, *pupils = self.adults(8)
        fee = r.choice([8000, 10000, 12000])
        for week in range((self.days - 3) // 7):
            start = 1 + 7 * week
            for i, q in enumerate(pupils):
                self.add(self.when(day=start + i % 5, hour=r.randrange(16, 20)), q, tutor, fee,
                         "mobile", label="H_tutor")
            self.add(self.when(day=start + 5, hour=12), tutor, home, fee * len(pupils) * 0.9,
                     "mobile", label="H_tutor")
        # стипендия пришла всем сразу, студент отдал родителям, те заплатили за квартиру
        fund = self.new_person(age=1500)
        parent, landlord, *students = self.adults(14)
        t = self.when(day=r.randrange(4, self.days - 4), hour=11)
        for q in students:
            self.add(t + timedelta(minutes=r.randrange(12)), fund, q, 52000, "web",
                     label="H_stipend")
        self.add(t + timedelta(minutes=35), students[0], parent, 47000, "mobile",
                 label="H_stipend")
        self.add(t + timedelta(minutes=60), parent, landlord, 45000, "mobile", label="H_stipend")
        # трое соседей поровну скинулись на аренду, сумма чуть ниже круглой
        owner, *tenants = self.adults(4)
        day = r.randrange(2, self.days - 3)
        share = r.choice([48000, 49000, 98000])
        for q in tenants:
            self.add(self.when(day=day, hour=r.randrange(9, 21)), q, owner, share, "mobile",
                     label="H_shared_rent")

    # --- schemes --------------------------------------------------------------
    def victim_parts(self, label="victim_parts"):
        """Жертва прислала сумму частями, «дроп» вывел одним переводом."""
        r = self.r
        victim, drop, boss = self.adult(), self.mule(), self.mule(False)
        t = self.when(hour=r.randrange(10, 19))
        total = 0
        for _ in range(r.randint(3, 5)):
            part = r.uniform(6e4, 9e4)
            total += part
            self.add(t, victim, drop, part, "mobile", label=label)
            t += timedelta(minutes=r.uniform(8, 25))
        self.add(t + timedelta(minutes=r.uniform(5, 40)), drop, boss, total * 0.97, "mobile",
                 label=label)

    def chain(self, label, hops=(3, 6), gap=(5, 45), keep=(0.93, 0.99), size=(2e5, 9e5),
              young=True):
        r = self.r
        victim = self.adult()
        nodes = [victim] + [self.mule(young) for _ in range(r.randint(*hops))]
        t = self.when()
        a = r.uniform(*size)
        for s, q in zip(nodes, nodes[1:]):
            self.add(t, s, q, a, label=label)
            t += timedelta(minutes=r.uniform(*gap))
            a *= r.uniform(*keep)

    def split_merge(self, label="split_merge", parts=(3, 5), merge=True):
        r = self.r
        victim, hub, sink = self.adult(), self.mule(), self.mule()
        k = r.randint(*parts)
        x = r.uniform(5e5, 1.2e6)
        t = self.when(hour=r.randrange(8, 20))
        self.add(t, victim, hub, x, label=label)
        for i in range(k):
            m = self.mule()
            a = x * 0.96 / k * r.uniform(0.9, 1.1)
            t1 = t + timedelta(minutes=8 + 4 * i)
            self.add(t1, hub, m, a, label=label)
            if merge:
                self.add(t1 + timedelta(minutes=r.uniform(10, 40)), m, sink, a * 0.97,
                         label=label)
            else:
                self.add(t1 + timedelta(minutes=r.uniform(10, 40)), m, self.mule(), a * 0.97,
                         "atm", label=label)

    def collector(self, label="collector", senders=(5, 10), spread_h=24, cash_delay_h=(1, 8),
                  cash_parts=1, young=True):
        r = self.r
        boss = self.mule(young)
        n = r.randint(*senders)
        t0 = self.when(day=r.randrange(1, self.days - 8))
        total = 0
        for q in self.adults(n):
            a = self.amt(26000, 0.4)
            total += a
            self.add(t0 + timedelta(hours=r.uniform(0, spread_h)), q, boss, a, label=label)
        t = t0 + timedelta(hours=spread_h + r.uniform(*cash_delay_h))
        for i in range(cash_parts):
            self.add(t + timedelta(minutes=30 * i), boss, self.mule(),
                     total * 0.96 / cash_parts, label=label)

    def structuring(self, label="struct", n=(3, 7), margin=(0.001, 0.008), threshold=None,
                    senders=1, gap_min=(10, 60)):
        r = self.r
        th = threshold or r.choice([50000, 100000, 200000, 500000])
        dst = self.mule()
        src = self.adults(senders)
        t = self.when(hour=r.randrange(8, 14))
        for i in range(r.randint(*n)):
            self.add(t, src[i % senders], dst, round(th * (1 - r.uniform(*margin)) / 100) * 100,
                     "mobile", label=label)
            t += timedelta(minutes=r.uniform(*gap_min))

    def takeover(self, label="night_burst", hour=3, k=(4, 6), gap=(1, 7), mult=(3, 12)):
        r = self.r
        v = self.adult()
        day = r.randrange(5, self.days - 2)
        t = self.when(day=day, hour=hour)
        m = r.uniform(*mult)
        for _ in range(r.randint(*k)):
            self.add(t, v, self.mule(False), v["med"] * m * r.uniform(0.8, 1.2), "mobile",
                     label=label)
            t += timedelta(minutes=r.uniform(*gap))

    def cycle(self, label="cycle", hops=(3, 4), gap_h=(0.5, 4)):
        r = self.r
        nodes = [self.adult()] + [self.mule(False) for _ in range(r.randint(*hops) - 1)]
        nodes.append(nodes[0])
        t = self.when(day=r.randrange(1, self.days - 10), hour=10)
        a = r.uniform(2e5, 5e5)
        for s, q in zip(nodes, nodes[1:]):
            self.add(t, s, q, a, "web", label=label)
            t += timedelta(hours=r.uniform(*gap_h))
            a *= 0.99

    def travel(self, label="travel_card", mult=(1.0, 4.0), channel="card"):
        r = self.r
        v = self.adult()
        d = r.randrange(3, self.days - 2)
        t = self.when(day=d, hour=r.randrange(10, 20))
        self.add(t, v, r.choice(self.merchants), self.amt(v["med"], 0.3), "card", label=None)
        self.add(t + timedelta(minutes=r.uniform(8, 30)), v, r.choice(self.merchants),
                 v["med"] * r.uniform(*mult), channel, city=FAR[v["city"]], label=label)

    def spike(self, label="spike_p2p"):
        a = self.adult()
        self.add(self.when(), a, self.mule(False), a["med"] * self.r.uniform(15, 50), label=label)

    def schemes(self, which):
        r = self.r
        table = {
            "chain": lambda: self.chain("chain"),
            "chain_slow_2to20h": lambda: self.chain("chain_slow_2to20h", gap=(120, 1200)),
            "chain_fee30": lambda: self.chain("chain_fee30", keep=(0.65, 0.72)),
            "chain_2hop": lambda: self.chain("chain_2hop", hops=(2, 2)),
            "chain_small_25_60k": lambda: self.chain("chain_small_25_60k", size=(2.5e4, 6e4)),
            "chain_oldmules": lambda: self.chain("chain_oldmules", young=False),
            "split_merge": lambda: self.split_merge(),
            "fanout_cashout": lambda: self.split_merge("fanout_cashout", merge=False),
            "collector": lambda: self.collector(),
            "collector_3senders": lambda: self.collector("collector_3senders", senders=(3, 3)),
            "collector_3day": lambda: self.collector("collector_3day", spread_h=72,
                                                     cash_delay_h=(2, 10)),
            "collector_cash_in3": lambda: self.collector("collector_cash_in3", cash_parts=3),
            "collector_late_cash": lambda: self.collector("collector_late_cash",
                                                          cash_delay_h=(60, 90)),
            "struct": lambda: self.structuring(),
            "struct_2to5pct": lambda: self.structuring("struct_2to5pct", margin=(0.025, 0.06)),
            "struct_2ops": lambda: self.structuring("struct_2ops", n=(2, 2)),
            "struct_other_thr": lambda: self.structuring("struct_other_thr",
                                                         threshold=r.choice([30000, 150000,
                                                                             300000])),
            "struct_multi_sender": lambda: self.structuring("struct_multi_sender", senders=4),
            "night_burst": lambda: self.takeover(),
            "day_burst": lambda: self.takeover("day_burst", hour=14),
            "night_slow_20to40min": lambda: self.takeover("night_slow_20to40min", hour=1,
                                                          gap=(20, 40)),
            "night_burst_small": lambda: self.takeover("night_burst_small", mult=(1.0, 2.0)),
            "cycle": lambda: self.cycle(),
            "cycle_slow_1to3d": lambda: self.cycle("cycle_slow_1to3d", hops=(3, 3),
                                                   gap_h=(26, 60)),
            "travel_card": lambda: self.travel(),
            "travel_card_usual_amt": lambda: self.travel("travel_card_usual_amt",
                                                         mult=(0.8, 1.6)),
            "spike_p2p": lambda: self.spike(),
        }
        for name in which:
            table[name]()


# schemes present in one "file"; each seed uses all of them once, spread over several files
GROUPS = [
    ["chain", "split_merge", "collector", "struct", "night_burst", "cycle", "travel_card",
     "spike_p2p"],
    ["chain_slow_2to20h", "fanout_cashout", "collector_3senders", "struct_2to5pct", "day_burst",
     "cycle_slow_1to3d", "travel_card_usual_amt"],
    ["chain_fee30", "chain_2hop", "collector_3day", "struct_2ops", "night_slow_20to40min"],
    ["chain_small_25_60k", "collector_cash_in3", "struct_other_thr", "night_burst_small"],
    ["chain_oldmules", "collector_late_cash", "struct_multi_sender"],
]


def make(seed, group, cfg=None):
    cfg = cfg or {}
    w = World(seed * 101 + group, people=cfg.get("people", 180),
              merchants=cfg.get("merchants", 14), days=cfg.get("days", 30),
              scale=cfg.get("scale", 1.0), tx_per_person=cfg.get("tx_per_person", 4.3))
    w.normal()
    w.payroll(cfg.get("companies", 2))
    w.honest_traps()
    for _ in range(cfg.get("repeat", 1)):
        w.schemes(GROUPS[group])
    if group == 0:  # в конце, чтобы остальные операции не зависели от этих
        w.everyday_lookalikes()
        w.victim_parts()
    df = pd.DataFrame(w.rows, columns=["transaction_id", "timestamp", "sender_account",
                                       "receiver_account", "amount", "channel", "city",
                                       "sender_account_age_days"])
    return df, w.truth


NAMES = {
    "chain": "цепочка посредников",
    "chain_2hop": "короткая цепочка (2 перевода)",
    "chain_small_25_60k": "цепочка небольшими суммами",
    "chain_oldmules": "цепочка через давно открытые счета",
    "chain_slow_2to20h": "медленная цепочка (паузы 2–20 часов)",
    "chain_fee30": "цепочка, посредник оставляет себе 30%",
    "split_merge": "раздробили и собрали",
    "fanout_cashout": "раздробили и вывели",
    "collector": "сбор от многих и вывод",
    "collector_3senders": "сбор всего от трёх отправителей",
    "collector_3day": "сбор растянут на три дня",
    "collector_cash_in3": "вывод собранного тремя частями",
    "collector_late_cash": "вывод собранного через 3 дня",
    "struct": "суммы чуть ниже порога",
    "struct_2to5pct": "ниже порога на 2,5–6%",
    "struct_2ops": "только две суммы ниже порога",
    "struct_other_thr": "нестандартный порог (30, 150, 300 тыс.)",
    "struct_multi_sender": "дробление с нескольких счетов",
    "night_burst": "захват счёта ночью",
    "day_burst": "захват счёта днём",
    "night_slow_20to40min": "захват счёта с паузами 20–40 минут",
    "night_burst_small": "захват счёта небольшими суммами",
    "cycle": "круговой перевод",
    "cycle_slow_1to3d": "медленный круг (1–3 дня на шаг)",
    "travel_card": "скопированная карта, сумма выше обычной",
    "travel_card_usual_amt": "скопированная карта, обычная сумма",
    "victim_parts": "клиент прислал частями, вывели одним переводом",
    "spike_p2p": "одиночный очень крупный перевод",
    "normal": "обычные операции",
    "H_big_merchant": "крупная покупка в магазине",
    "H_big_p2p": "крупный перевод человеку (долг, машина)",
    "H_chipin": "друзья скинулись",
    "H_chipin_pay": "организатор оплатил покупку",
    "H_family": "родственник сразу переслал деньги дальше",
    "H_gift": "сбор на подарок",
    "H_rent": "аренда или кредит каждый месяц",
    "H_trip": "поездка в другой город",
    "H_tutor": "репетитор: одни и те же ученики каждую неделю",
    "H_stipend": "стипендия, деньги родителям, оплата квартиры",
    "H_shared_rent": "соседи поровну скинулись на аренду",
}


def labelled_sample(seed: int = 999) -> pd.DataFrame:
    """Размеченный синтетический файл для показа расчёта precision и recall."""
    w = World(seed)
    w.normal()
    w.payroll()
    w.honest_traps()
    w.schemes(GROUPS[0] + GROUPS[1])
    df = pd.DataFrame(w.rows, columns=["transaction_id", "timestamp", "sender_account",
                                       "receiver_account", "amount", "channel", "city",
                                       "sender_account_age_days"])
    df["is_suspicious"] = [int(bool(w.truth[t]) and not w.truth[t].startswith("H_"))
                           for t in df["transaction_id"]]
    df = df.sort_values(["timestamp", "transaction_id"]).reset_index(drop=True)
    df["timestamp"] = df["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
    return df


def run(seeds: int, config: dict | None = None) -> dict[str, list[int]]:
    """Счётчики по видам: [получили 70+, всего операций, получили 40–69]."""
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    jobs = [(seed, group, config) for seed in range(seeds) for group in range(len(GROUPS))]
    with ProcessPoolExecutor() as pool:  # файлы независимы: считаем на всех ядрах
        for counts in pool.map(_one_file, jobs):
            for kind, numbers in counts.items():
                for i, number in enumerate(numbers):
                    totals[kind][i] += number
    return dict(totals)


def _one_file(job: tuple) -> dict[str, tuple[int, int, int]]:
    frame, truth = make(*job)
    scores = analyze(frame).transactions
    kinds = scores["transaction_id"].map(lambda tid: truth[tid] or "normal")
    return {kind: (int((group >= HIGH).sum()), len(group),
                   int(group.between(MEDIUM, HIGH - 1).sum()))
            for kind, group in scores["risk_score"].groupby(kinds, sort=False)}


def summarise(totals: dict[str, list[int]]) -> dict[str, float]:
    honest = {k for k in totals if k == "normal" or k.startswith("H_")}
    found = sum(totals[k][0] for k in totals if k not in honest)
    planted = sum(totals[k][1] for k in totals if k not in honest)
    alarms = sum(totals[k][0] for k in honest)
    clean = sum(totals[k][1] for k in honest)
    return {"recall": found / planted, "false_alarms": alarms / clean,
            "precision": found / max(1, found + alarms),
            "found": found, "planted": planted, "alarms": alarms, "clean": clean}


def travel_note(totals: dict[str, list[int]]) -> list[str]:
    """Почему скопированная карта с обычной суммой не попадает в высокий риск."""
    if "travel_card_usual_amt" not in totals:
        return []
    _, count, medium = totals["travel_card_usual_amt"]
    return ["Скопированная карта с обычной суммой в высокий риск не попадает намеренно: "
            "единственный признак там — город, а он не может быть единственным основанием. "
            f"Средний риск (40–69) получили {medium} из {count} таких операций, аналитик их видит.",
            ""]


def report(totals: dict[str, list[int]], seeds: int) -> str:
    s = summarise(totals)

    def table(kinds: list[str], column: str) -> list[str]:
        rows = [f"| вид | {column} | операций |", "|---|---|---|"]
        for kind in sorted(kinds, key=lambda k: -totals[k][0] / totals[k][1]):
            flagged, total = totals[kind][:2]
            digits = 0 if column.startswith("получили") else 1
            rows.append(f"| {NAMES[kind]} | {flagged / total:.{digits}%} | {total} |")
        return rows

    schemes = [k for k in totals if k in NAMES and k != "normal" and not k.startswith("H_")]
    honest = [k for k in totals if k == "normal" or k.startswith("H_")]
    return "\n".join([
        "# Проверка на новых (синтетических) данных",
        "",
        "Это не данные организаторов и не точность на разметке жюри: файлы созданы скриптом",
        "`scripts/benchmark.py`, схемы придуманы авторами правил, поэтому цифры оптимистичны.",
        f"Наборов: {seeds * len(GROUPS)}, операций: {s['planted'] + s['clean']}.",
        "",
        f"* Найдено операций из подложенных схем (полнота): **{s['recall']:.0%}**",
        f"* Честных операций с оценкой 70+ (ложные тревоги): **{s['false_alarms']:.2%}**",
        f"* Доля настоящих схем среди всех 70+ (точность): **{s['precision']:.0%}** "
        "(зависит от того, сколько схем мы подложили)",
        "",
        "## Что система находит и что пропускает",
        "",
        *table(schemes, "получили 70+"),
        "",
        *travel_note(totals),
        "## Где система ошибается на честных операциях",
        "",
        *table(honest, "ложно получили 70+"),
        "",
    ])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sample", action="store_true",
                        help="записать data/labelled_demo_synthetic.csv и выйти")
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "benchmark.md")
    args = parser.parse_args()
    if args.sample:
        path = ROOT / "data" / "labelled_demo_synthetic.csv"
        labelled_sample().to_csv(path, index=False, lineterminator="\n")
        print(f"Сохранено: {path}")
        return
    totals = run(args.seeds)
    args.out.write_text(report(totals, args.seeds), encoding="utf-8", newline="\n")
    s = summarise(totals)
    print(f"Полнота {s['recall']:.3f}, ложные тревоги {s['false_alarms']:.4f}, "
          f"точность {s['precision']:.3f}")
    print(f"Сохранено: {args.out}")


if __name__ == "__main__":
    main()
