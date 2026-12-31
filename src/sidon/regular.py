# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The bills that come again: which ones, when, and how much. An amount can change, as for electricity.

A cafe can also cost 40.00 in each of 3 months. The day shows the difference: a bill comes about 1 month after the last one,
and a visit does not. Sidon looks at the days between 2 payments and not at the calendar, because a bill can come on 1 May and
31 May, and then on 1 July. If a payment is missing, Sidon says it only when the statements reach that day."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import labels
from .home import GIFT, is_liability
from .months import day_shift, days_apart, last_day, of, shift

if TYPE_CHECKING:
    from .dashboard import Page

NOT_SPENT = ("Income", GIFT, "Transfer", "Value change", "Duplicate", "Fees and interest")
#: Every: the fewest and the most days between 2 payments, and how many payments show it.
RHYTHMS = {"week": (6, 8, 6), "two weeks": (12, 16, 5), "month": (24, 38, 3), "quarter": (80, 102, 3), "year": (350, 380, 2)}
#: Bills with these words, or in these categories, can cost another amount each time.
CAN_CHANGE = {"Utilities", "Housing", "Education"}
BILL_WORDS = re.compile(r"(?i)\b(?:insurance|insur|membership|subscription|premium|utility|utilities|dues|tuition|storage|plan|gym|fitness|wireless|broadband|energy|electric\w*|water|gas)\b")
STEADY = 1.05
#: A bill with a free amount and no such word needs more payments, on almost the same day.
MANY, NEAR = 5, 3
SPREAD = 7
#: In a shop where people go often, almost equal amounts are no proof. The amounts must be equal, or the bill needs more payments.
VISITS = {"Groceries", "Eating out", "Shopping", "Transport", "Other"}
#: After the usual day, wait so long before a payment is missing.
WAIT = 8


@dataclass
class Bill:
    name: str
    text: str
    every: str
    day: int
    amounts: list[int]  # the last ones, the oldest first
    last: str
    next: str
    category: str
    account: str
    lines: list[str]
    #: `lines` are the payments of the last rhythm. After a month without a payment, the older ones are only here.
    ever: list[str]

    @property
    def steady(self) -> bool:
        """The same amount each time. 1 other amount in the last 4 is a one-time cost, such as a call to another country."""
        *before, now = self.amounts[-4:]
        same = [a for a in before if max(a, now) <= min(a, now) * STEADY]
        return len(same) >= min(2, len(before)) and all(now * 0.6 <= a <= now * 1.6 for a in before if len(before) == 3)

    @property
    def usual(self) -> int:
        """What the next payment costs: the last amount of a steady bill, or else the average."""
        return self.amounts[-1] if self.steady or self.new_price else round(sum(self.amounts[-3:]) / len(self.amounts[-3:]))

    @property
    def new_price(self) -> int | None:
        """The price before, if a steady bill has a new price since the last payment."""
        if len(self.amounts) < 3:
            return None
        *_, a, b, now = self.amounts
        return b if max(a, b) <= min(a, b) * 1.01 and (now > b * 1.03 or now * 1.03 < b) and b * 0.6 <= now <= b * 1.6 else None


def _spread(days: list[int]) -> int:
    """How far apart these days of a month are. The 31st and the 1st are 1 day apart."""
    ordered = sorted(set(days))
    gaps = [b - a for a, b in zip(ordered, [*ordered[1:], ordered[0] + 31], strict=True)]
    return 31 - max(gaps)


def _rhythm(rows: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]] | None:
    """The usual time between the last payments, and these payments."""
    days = [x["date"] for x in rows]
    for every, (low, high, least) in RHYTHMS.items():
        run = 1
        while run < len(days) and low <= days_apart(days[-run - 1], days[-run]) <= high:
            run += 1
        if run >= least:
            return every, rows[-run:]
    return None


def _bill(page: Page, rows: list[dict[str, Any]], part: bool = False) -> Bill | None:
    """`part`: the shop has other payments too, so these need a clearer rhythm."""
    found = _rhythm(rows)
    if not found:
        return None
    every, run = found
    amounts, days = [-x["flow"] for x in run], [int(x["date"][8:]) for x in run[-6:]]
    line = run[-1]
    low, high, _ = RHYTHMS[every]
    step = {"week": 7, "two weeks": 14}.get(every) or round(sum(days_apart(a["date"], b["date"]) for a, b in zip(run, run[1:], strict=False)) / (len(run) - 1))
    out = Bill(page.shop(line), line["text"], every, days[-1], amounts, line["date"], day_shift(line["date"], min(max(step, low), high)), line["category"], line["account"], [x["id"] for x in run], [x["id"] for x in rows if -x["flow"] <= 2 * max(amounts)])
    if every in ("month", "quarter", "year") and _spread(days) > SPREAD:
        return None
    if part and (len(run) <= RHYTHMS[every][2] or (every not in ("week", "two weeks") and _spread(days) > NEAR)):
        return None
    if line["category"] in VISITS and every == "month" and len(run) < MANY and (max(amounts[-3:]) > min(amounts[-3:]) * 1.01 or _spread(days) > NEAR + 1):
        return None
    if out.steady or out.new_price is not None:
        return out if every not in ("week", "two weeks") or max(amounts) <= min(amounts) * STEADY else None
    if every in ("week", "two weeks", "year") or max(amounts[-3:]) > 4 * min(amounts[-3:]):
        return None
    clear = line["category"] in CAN_CHANGE or bool(BILL_WORDS.search(re.sub(r"[\W_]+", " ", line["text"])))
    return out if clear or (len(run) >= MANY and _spread(days) <= NEAR) else None


def find(page: Page, month: str) -> list[Bill]:
    """The regular bills up to the end of this month that the user did not name, the largest first. A bill that stopped long ago is not there.
    The page keeps them, because 5 parts of the dashboard ask for the same month."""
    if month not in page.found:
        page.found[month] = _find(page, month)
    return list(page.found[month])


def _find(page: Page, month: str) -> list[Bill]:
    end = last_day(month)
    out = []
    for rows in _shops(page).values():
        mine = [x for x in rows if x["date"] <= end]
        if len(mine) < 2:
            continue
        whole = _bill(page, mine)
        # 1 company can take 2 payments each month, each with its own amount. In a shop with many visits, 3 equal amounts can be chance.
        some = [whole] if whole else [b for part in _by_amount(mine) if (b := _bill(page, part, True))]
        out += [b for b in some if day_shift(b.last, RHYTHMS[b.every][1] + WAIT) >= f"{month}-01"]
    return sorted(out, key=lambda b: (-b.usual, b.name))


def _shops(page: Page) -> dict[str, list[dict[str, Any]]]:
    """The spending of each shop, the oldest line first. The page keeps it, because each month asks for it."""
    if page.by_shop is None:
        page.by_shop = defaultdict(list)
        rows = [x | {"id": i} for i, x in page.tracker["lines"].items() if x["flow"] < 0 and x["category"] not in NOT_SPENT and not _on_a_loan(page, x)]
        rows = [x for x in rows if not any(b["match"].upper() in x["text"].upper() for b in page.bills)]
        # A bank can print the same shop in 2 ways, such as "EXAMPLEPLUS 800-555-0100" and "EXAMPLE PLUS SHELBY".
        known = {labels.key(name): name for x in rows if (name := page.shop(x))}
        one = {k["key"]: shop for shop, same in labels.groups([(name, {"key": k}) for k, name in known.items()]) for k in same}
        for x in sorted(rows, key=lambda x: (x["date"], x["id"])):
            page.by_shop[one[labels.key(page.shop(x))]].append(x)
    return page.by_shop


def _on_a_loan(page: Page, line: dict[str, Any]) -> bool:
    """The interest and the fees on the statement of a loan come each month, and they are no bill of their own."""
    account = page.accounts.get(line["account"])
    return bool(account and is_liability(account) and account["kind"] != "card")


def _by_amount(rows: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    out: list[list[dict[str, Any]]] = []
    for x in sorted(rows, key=lambda x: -x["flow"]):
        if out and -x["flow"] <= -out[-1][0]["flow"] * 1.01:
            out[-1].append(x)
        else:
            out.append([x])
    return [sorted(part, key=lambda x: (x["date"], x["id"])) for part in out if len(part) >= 2]


def stopped(page: Page, month: str) -> list[Bill]:
    """The bills that did not come on their day in this month, and the statements reach that day. Sidon says it 1 time."""
    out = []
    for b in find(page, month):
        due = day_shift(b.last, RHYTHMS[b.every][1])
        if of(b.next) == month and b.every in ("month", "quarter", "year") and len(b.amounts) >= (4 if b.every == "month" else 3) and day_shift(due, WAIT) <= page.reach.get(b.account, ""):
            out.append(b)
    return out


def paid(page: Page, bill: dict[str, Any]) -> dict[str, tuple[str, int]]:
    """For a bill that the user named: the day and the amount for each month. A payment on 31 May after one on 1 May is the one for June."""
    rows = sorted((x["date"], -x["flow"]) for x in page.tracker["lines"].values()
                  if x["flow"] < 0 and x["category"] != "Duplicate" and bill["match"].upper() in x["text"].upper())  # fmt: skip
    if bill["every"] != "month":
        out: dict[str, tuple[str, int]] = {}
        for day, amount in rows:
            out[of(day)] = (out.get(of(day), (day, 0))[0], out.get(of(day), (day, 0))[1] + amount)
        return out
    # The parts of 1 payment, such as the interest of a loan, have almost the same day.
    times: list[tuple[str, int]] = []
    for day, amount in rows:
        if times and days_apart(times[-1][0], day) <= 3:
            times[-1] = (times[-1][0], times[-1][1] + amount)
        else:
            times.append((day, amount))
    out = {}
    far = lambda a, b: days_apart(a, b) >= 20  # noqa: E731
    # With 2 payments each month, both count in it. With 1, no month has 2.
    single = sum(far(a[0], b[0]) for a, b in zip(times, times[1:], strict=False)) > len(times) // 2
    for n, (day, amount) in enumerate(times):
        month = _month_of(day, _due([int(d[8:]) for d, _ in times[max(n - 3, 0) : n + 4]], bill.get("day", 1)))
        if single and month in out and far(out[month][0], day):
            month = shift(month, 1)
        old = out.get(month, (day, 0))
        out[month] = (old[0], old[1] + amount)
    return dict(sorted(out.items()))


def _due(days: list[int], said: int) -> int:
    """The day of the month to which these payments are nearest. The 31st and the 1st are 1 day apart. If 2 days fit, the day that the user gave decides."""
    apart = lambda a, b: min(abs(a - b), 31 - abs(a - b))  # noqa: E731
    return min(range(1, 32), key=lambda d: (sum(apart(d, x) for x in days), apart(d, said), d))


def _month_of(day: str, due: int) -> str:
    """The month for which a payment is: 31 May pays June, if the bill is due on the 1st."""
    month = of(day)
    return min((month, shift(month, 1), shift(month, -1)), key=lambda m: days_apart(day, min(last_day(m), f"{m}-{due:02d}")))
