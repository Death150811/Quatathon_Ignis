"""Данные «Ленты денег»: рисунок схемы во времени, один и тот же в приложении и на сайте."""

from __future__ import annotations

from .accounts import UNKNOWN
from .engine import Analysis
from .tracing import Flow

MAX_DRAWN = 40  # больше переводов на одной картинке не прочитать, и браузер подвисает


def largest_flows(flows: list, limit: int = MAX_DRAWN) -> list:
    """Самые крупные переводы в прежнем порядке — для картинок больших дел."""
    if len(flows) <= limit:
        return flows
    keep = sorted(range(len(flows)), key=lambda i: (-flows[i].amount, i))[:limit]
    return [flows[i] for i in sorted(keep)]


def tape_data(analysis: Analysis, flows: list[Flow], title: str, summary: str,
              alarm: dict | None = None) -> dict:
    """Данные «Ленты денег»: переводы по времени и подписи счетов."""
    flows = largest_flows(flows)
    accounts = analysis.accounts.set_index("account")
    reasons = dict(zip(analysis.transactions["transaction_id"], analysis.transactions["reasons"]))
    came: dict[str, Flow] = {}
    rows = []
    for flow in flows:
        before = came.get(flow.sender)
        rows.append({
            "tid": flow.tid, "from": flow.sender, "to": flow.receiver, "amount": flow.amount,
            "minute": (flow.time - flows[0].time).total_seconds() / 60,
            "pause": (flow.time - before.time).total_seconds() / 60 if before else None,
            "clock": f"{flow.time:%H:%M}", "day": f"{flow.time:%d.%m}",
            "at": f"{flow.time:%d.%m, %H:%M}", "reason": reasons[flow.tid][0],
        })
        came[flow.receiver] = flow
    names = dict.fromkeys(a for f in flows for a in (f.sender, f.receiver))
    data = {
        "title": title, "summary": summary.rstrip(".") + ".", "start": "Начало движения денег.",
        "began": flows[0].time.isoformat(), "flows": rows,
        "accounts": {a: {
            "level": accounts.loc[a, "level"], "score": int(accounts.loc[a, "risk_score"]),
            "role": "" if accounts.loc[a, "role"] == UNKNOWN else accounts.loc[a, "role"].lower(),
        } for a in names},
    }
    shown = [f.tid for f in flows]
    if alarm and alarm["tid"] in shown:
        data["alarm"] = {"index": shown.index(alarm["tid"]), "text": alarm["text"]}
    return data
