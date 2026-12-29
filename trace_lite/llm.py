"""Необязательный ответ внешней модели (Claude API).

Наружу уходят только посчитанные признаки и номера операций. Суммы из текстов убираются,
номера счетов и названия городов заменяются условными обозначениями и подставляются
обратно уже на компьютере аналитика. Библиотека anthropic импортируется только по нажатию
кнопки: без неё и без ключа приложение работает полностью.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .engine import Analysis
from .notes import account_operations
from .rules import RULES
from .scoring import HIGH

MODEL = "claude-opus-5-6"
MAX_OPERATIONS = 10
DEFAULT_QUESTION = "Объясни, почему этот счёт стоит проверить и с чего начать."

SYSTEM = """Ты помогаешь банковскому аналитику разобраться в результатах автоматической \
проверки переводов. Тебе передают только посчитанные признаки одного счёта.

Правила ответа:
- отвечай по-русски, простыми словами, не длиннее 200 слов;
- опирайся только на переданные признаки, ничего не придумывай; если данных для ответа нет, \
так и скажи;
- после каждого утверждения об операции ставь её номер в квадратных скобках, например [T000123];
- счета и города называй так же, как в данных (SUBJ, CP1, CITY1);
- не называй никого виновным или мошенником и не предлагай блокировать деньги: это очередь на \
проверку, решение принимает человек;
- назови хотя бы одно возможное обычное объяснение и что проверить."""


class LLMUnavailable(Exception):
    """Ответ модели получить не удалось; текст годится для показа пользователю."""


@dataclass(frozen=True)
class Payload:
    data: dict  # ровно это уходит в запрос
    aliases: dict[str, str]  # настоящее значение -> обозначение

    @property
    def operation_ids(self) -> set[str]:
        return {op["id"] for op in self.data["операции"]}


@dataclass(frozen=True)
class LLMAnswer:
    text: str  # обозначения уже заменены на настоящие счета и города
    cited: list[str]  # номера операций из запроса, на которые сослалась модель
    unknown: list[str]  # ссылки, которых в запросе не было
    truncated: bool


# Слово целиком: номера счетов ищутся по словарю, поэтому их число не замедляет замену.
WORD = re.compile(r"[\w\-./]+")
# Номер из шести и более цифр спутать не с чем, он заменяется всегда. Перед коротким номером из
# одних цифр должно стоять то, что по смыслу называет счёт.
ACCOUNT_BEFORE = re.compile(r"(?:сч[её]т\w*|отправител\w*|получател\w*|собрали на|источник:"
                            r"|перевод от|>)\s*$", re.I)
ALIAS = re.compile(r"(?<![A-Za-z0-9_])(?:SUBJ|CP\d+|CITY\d+)(?![A-Za-z0-9_])")


def _replace(text: str, mapping: dict[str, str]) -> str:
    """Замена номеров счетов и городов на обозначения.

    Счёт с номером вроде «1» не должен заменяться в «через 1 мин», поэтому короткие номера
    из одних цифр заменяются только там, где стоит счёт."""
    spaced = sorted((k for k in mapping if not WORD.fullmatch(k)), key=len, reverse=True)
    if spaced:  # названия с пробелами и другими знаками
        pattern = "|".join(re.escape(k) for k in spaced)
        text = re.sub(rf"(?<!\w)(?:{pattern})(?!\w)", lambda m: mapping[m.group(0)], text)

    def swap(match: re.Match) -> str:
        word = match.group(0)
        core = word.rstrip(".-/")  # точка или тире в конце предложения
        if core not in mapping:
            return word
        if (core.isdigit() and len(core) < 6
                and not ACCOUNT_BEFORE.search(match.string, max(0, match.start() - 20),
                                              match.start())
                and not match.string[match.end():].lstrip().startswith(">")):
            return word
        return mapping[core] + word[len(core):]

    return WORD.sub(swap, text)


SUM = r"\d[\d\s]*₸"


def _without_sums(text: str) -> str:
    """«в 16 раз выше обычной (279 000 ₸ против 17 000 ₸)» -> «в 16 раз выше обычной»."""
    return re.sub(SUM, "[сумма]", re.sub(rf"\s*\([^()]*{SUM}[^()]*\)", "", text))


def hide(payload: Payload, text: str) -> str:
    return _replace(_without_sums(text), payload.aliases)


def reveal(payload: Payload, text: str) -> str:
    values = {alias: value for value, alias in payload.aliases.items()}
    return ALIAS.sub(lambda m: values.get(m.group(0), m.group(0)), text)


def build_payload(analysis: Analysis, account: str) -> Payload:
    """Признаки счёта без номеров счетов и названий городов."""
    row = analysis.accounts.set_index("account").loc[account]
    operations = account_operations(analysis, account)
    key = operations.sort_values(["risk_score", "amount"], ascending=False).head(MAX_OPERATIONS)

    aliases = {account: "SUBJ"}
    partners = list(key["sender_account"]) + list(key["receiver_account"])
    # Обозначения есть у всех счетов: номер, вписанный в вопрос, тоже не уйдёт наружу.
    for name in dict.fromkeys(partners + list(analysis.accounts["account"])):
        aliases.setdefault(name, f"CP{len(aliases)}")
    cities = sorted({c for c in analysis.transactions["city"].dropna() if str(c).strip()})
    for number, city in enumerate(cities, 1):
        aliases.setdefault(city, f"CITY{number}")

    hidden = Payload({}, aliases)
    data = {
        "счёт": "SUBJ",
        "оценка": int(row["risk_score"]),
        "уровень": row["level"],
        "роль": row["role"],
        "метки": list(row["tags"]),
        "причины": [hide(hidden, r) for r in row["reasons"]],
        "из чего складывается": {k: round(100 * v) for k, v in row["components"].items()},
        "сводка": {
            "отправлено операций": int(row["sent_count"]),
            "получено операций": int(row["received_count"]),
            "отправлено от полученного, %": (
                round(100 * float(row["sent_sum"]) / float(row["received_sum"]))
                if row["received_sum"] else None),
            "контрагентов": int(row["counterparties"]),
            f"операций с оценкой {HIGH}+": int(row["high_risk_count"]),
        },
        "операции": [{
            "id": op.transaction_id,
            "направление": "исходящая" if op.sender_account == account else "входящая",
            "контрагент": aliases[op.receiver_account if op.sender_account == account
                                  else op.sender_account],
            "оценка": int(op.risk_score),
            "признаки": [hide(hidden, f"{RULES[s.rule].title}: {s.text}")
                         for s in analysis.signals[op.transaction_id]],
        } for op in key.itertuples()],
    }
    return Payload(data, aliases)


def check_answer(payload: Payload, text: str) -> tuple[list[str], list[str]]:
    """Какие ссылки в квадратных скобках есть в запросе, а каких там не было."""
    known = payload.operation_ids
    sent = json.dumps(payload.data, ensure_ascii=False)
    allowed = set(ALIAS.findall(sent))
    cited, unknown = [], []
    for group in re.findall(r"\[([^\]\n]{1,80})\]", text):
        for token in (t.strip() for t in re.split(r"[,;]", group)):
            if token in known:
                cited.append(token)
            elif token and token not in allowed and re.search(r"\d", token):
                unknown.append(token)
    return list(dict.fromkeys(cited)), list(dict.fromkeys(unknown))


def request_text(payload: Payload, question: str) -> str:
    return (f"Признаки счёта (JSON):\n{json.dumps(payload.data, ensure_ascii=False)}\n\n"
            f"Вопрос аналитика: {hide(payload, question.strip() or DEFAULT_QUESTION)}")


def ask(payload: Payload, question: str, api_key: str | None = None) -> LLMAnswer:
    """Один запрос к Claude API. Без api_key берутся учётные данные из окружения."""
    try:
        import anthropic
    except ImportError as error:
        raise LLMUnavailable("Библиотека anthropic не установлена или не загрузилась. "
                             "Выполните: pip install -r requirements-ai.txt") from error

    try:
        client = anthropic.Anthropic(api_key=api_key or None, timeout=60.0, max_retries=1)
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=8000,
            system=SYSTEM,
            # Если модель откажется отвечать, запрос повторит запасная.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": request_text(payload, question)}],
        )
    except anthropic.AuthenticationError as error:
        raise LLMUnavailable("Ключ API не принят. Проверьте ключ.") from error
    except anthropic.PermissionDeniedError as error:
        raise LLMUnavailable("У ключа нет доступа к этой модели.") from error
    except anthropic.RateLimitError as error:
        raise LLMUnavailable("Превышен лимит запросов. Повторите позже.") from error
    except anthropic.APIStatusError as error:
        raise LLMUnavailable(f"Сервис вернул ошибку {error.status_code}. "
                             "Повторите позже.") from error
    except anthropic.APIConnectionError as error:
        raise LLMUnavailable("Нет связи с сервисом. Локальные ответы выше работают без "
                             "интернета.") from error
    except (anthropic.AnthropicError, TypeError) as error:
        # SDK без учётных данных сообщает об этом TypeError при первом запросе.
        raise LLMUnavailable("Не найден ключ API. Введите ключ или задайте переменную "
                             "ANTHROPIC_API_KEY.") from error

    if response.stop_reason == "refusal":
        raise LLMUnavailable("Модель отказалась отвечать на этот вопрос.")
    text = "\n".join(b.text for b in response.content if b.type == "text").strip()
    if not text:
        raise LLMUnavailable("Модель не вернула ответ. Повторите запрос.")
    cited, unknown = check_answer(payload, text)
    return LLMAnswer(reveal(payload, text), cited, unknown,
                     truncated=response.stop_reason == "max_tokens")
