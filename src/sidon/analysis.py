# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""The Analysis tab: what Sidon finds in a month by itself, and the notes that the AI assistant writes about it.

Every fact here is a calculation on the results of the tracker. A note of the assistant can use only amounts
and percentages that Sidon knows for this month. So a number that nobody calculated never reaches the
dashboard, and a note goes away when its numbers change."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

from . import forecast, money, rates, regular
from .home import GIFT, Home, SidonError, is_liability
from .months import day_name, day_shift, days_apart, name, of, shift
from .readers.moves import BACK
from .setup_flow import EVERY

if TYPE_CHECKING:
    from .dashboard import Page

#: What a note can be, and the sign in front of it.
KINDS = {"watch": "\u26a0\ufe0f", "good": "\u2705", "idea": "\U0001f4a1", "report": "\U0001f4cb"}
#: For a report on an idea of an earlier month.
STATES = {"done": "Done", "better": "Better", "mixed": "Mixed", "worse": "Worse"}
MOST = 6
#: The 2 halves of a transfer can be this many days apart.
WAIT = 5
NOT_SPENT = ("Income", GIFT, "Transfer", "Value change", "Duplicate")
#: The signs of the facts that ask the user for something, although nothing is wrong: a bill that is not in the list, one that did
#: not come, one that comes next month, and what the interest costs.
ASKS = ("\U0001f501", "\U0001f50d", "\U0001f5d3\ufe0f", "\U0001f4c5")


def percent(part: float, whole: float) -> int:
    return round(100 * part / whole) if whole else 0


def before(page: Page, month: str, count: int = 3) -> list[str]:
    """The months just before this one, the newest last. A gap, or a month with a missing statement, ends the list."""
    out: list[str] = []
    while len(out) < count and (last := shift(out[0] if out else month, -1)) in page.months and not page.not_complete(last, spending=True):
        out.insert(0, last)
    return out


def average(values: list[int]) -> int:
    return round(sum(values) / len(values)) if values else 0


def numbers(page: Page, month: str) -> dict[str, Any]:
    """Every number that a note about this month can use. The amounts are whole numbers in the smallest unit."""
    income, spending = page.flow(month)
    past = before(page, month)
    flows = [page.flow(m) for m in past]
    spent = sum(spending.values())
    out: dict[str, Any] = {
        "month": month, "not_complete": page.not_complete(month), "compared_with": past, "income": income, "spending": spent, "kept": income - spent,
        "categories": [], "net_worth": page.worth(month), "debts": [], "accounts": {},
    }  # fmt: skip
    if gifts := page.gifts(month):
        out["gifts_and_support"] = gifts  # A part of the income.
    if income > 0:
        out["kept_percent"] = percent(income - spent, income)
    if past:
        usual = average([sum(s.values()) for _, s in flows])
        out |= {"usual_spending": usual, "more_than_usual": spent - usual, "usual_income": average([i for i, _ in flows])}
        out["last_month"] = {"income": flows[-1][0], "spending": sum(flows[-1][1].values()), "net_worth": page.worth(past[-1])}
        if usual > 0:
            out["more_than_usual_percent"] = percent(spent - usual, usual)
        if out["usual_income"] > 0:
            out["usual_kept_percent"] = percent(out["usual_income"] - usual, out["usual_income"])
        if None not in (out["net_worth"], out["last_month"]["net_worth"]):
            out["net_worth_change"] = out["net_worth"] - out["last_month"]["net_worth"]
    if why := page.why(month):
        out["why_net_worth_changed"] = {"kept": why["kept"], "change_in_value": why["value"], "transfers_with_1_side": why["one_side"],
                                        "different_dates": why["dates"], "no_line_explains_it": why["no_reason"]}  # fmt: skip
    for category in sorted({*spending, *(c for _, s in flows for c in s)}):
        row = {"name": category, "amount": spending.get(category, 0), "percent": percent(spending.get(category, 0), spent)}
        if past:
            row["usual"] = average([s.get(category, 0) for _, s in flows])
            row["more_than_usual"] = row["amount"] - row["usual"]
            if row["usual"] > 0:
                row["more_than_usual_percent"] = percent(row["more_than_usual"], row["usual"])
        out["categories"].append(row)
    seen = page.tracker["balances"].get(month, {})
    for i, balance in seen.items():
        account = page.accounts[i]
        out["accounts"][account["name"]] = balance["amount"]
        if is_liability(account) and not account.get("closed"):
            out["debts"].append(_debt(page, month, account, balance["amount"]))
    if found := page.portfolio(month):
        out["portfolio"] = found
    if done := forecast.grade(page, month):
        out["forecast_of_this_month"] = {"spending": done["amount"], "from": done["low"], "to": done["high"], "result": "above" if done["outside"] > 0 else "below" if done["outside"] else "inside"}
    if (coming := shift(month, 1)) >= page.now and (said := forecast.look(page, coming)):
        out["forecast_for_next_month"] = {"month": coming, "spending": said["amount"], "from": said["low"], "to": said["high"], "regular_bills": said["bills"], **({"large_costs": said["planned"]} if said.get("planned") else {}), "kept": said["income"] - said["amount"]}
    return out


def _debt(page: Page, month: str, account: dict[str, Any], owed: int) -> dict[str, Any]:
    rate, source = rates.known(account, page.statements)
    d = account.get("details", {}) | ({"rate": rate} if rate else {})
    row = {"name": account["name"], "kind": account["kind"], "owed": owed}
    row |= {k: d[k] for k in ("limit", "rate", "payment") if k in d}
    if rate and account["kind"] != "card":
        row["rate_from"] = source
    if d.get("limit"):
        row["limit_used_percent"] = percent(max(owed, 0), d["limit"])
    # A card that the user pays in full costs no interest, so its rate alone says nothing.
    recent = {month, *before(page, month)}
    pays = account["kind"] != "card" or any(
        x["account"] == account["id"] and x["category"] == "Fees and interest" and x["flow"] < 0 for m in recent for x in page.lines[m]
    )
    if "rate" in d and owed > 0 and pays:
        row["interest_each_month"] = round(owed * float(d["rate"]) / 1200)
        if d.get("payment") and account["kind"] != "card":
            row["ends"] = _end(month, owed, float(d["rate"]) / 1200, d["payment"])
            before_it = page.tracker["balances"].get(shift(month, -1), {}).get(account["id"], {}).get("amount", 0)
            if row["ends"] == "never" and owed < before_it:
                del row["ends"]  # The debt goes down, so this payment is not the whole one.
    return row


def _end(month: str, owed: int, rate: float, payment: int) -> str:
    """The month of the last payment, if the rate and the payment stay the same. "never" when the payment is too small."""
    return _payoff(month, owed, rate, payment)[0]


def _payoff(month: str, owed: int, rate: float, payment: int) -> tuple[str, int]:
    """The month of the last payment, and the interest until then."""
    if payment <= owed * rate:
        return "never", 0
    left, count, interest = float(owed), 0, 0.0
    while left > 0 and count < 1200:
        interest += left * rate
        left, count = left * (1 + rate) - payment, count + 1
    return shift(month, count), round(interest)


def _more(page: Page, payment: int) -> int:
    """About a tenth of the payment, as a round amount."""
    part, unit = payment // 10, 10 ** money.decimals(page.currency)
    size = max(unit, 10 ** (len(str(max(part, 1))) - 1))
    return max(1, -(-part // size)) * size


def loans(page: Page, month: str) -> list[dict[str, Any]]:
    """Each loan with a debt in this month. If its rate and its payment are known, also its last month and the interest until then."""
    out = []
    for i, balance in page.tracker["balances"].get(month, {}).items():
        a = page.accounts[i]
        if is_liability(a) and a["kind"] != "card" and not a.get("closed") and balance["amount"] > 0:
            row = _debt(page, month, a, balance["amount"]) | {"id": i}
            if row.get("ends", "never") != "never":
                row["interest_left"] = _payoff(month, row["owed"], float(row["rate"]) / 1200, row["payment"])[1]
                extra = _more(page, row["payment"])
                ends, interest = _payoff(month, row["owed"], float(row["rate"]) / 1200, row["payment"] + extra)
                if ends < row["ends"]:
                    row["pay_more"] = {"each_month": extra, "ends": ends, "less_interest": row["interest_left"] - interest}
            out.append(row)
    return sorted(out, key=lambda d: (-d["owed"], d["name"]))


def facts(page: Page, month: str) -> list[dict[str, str]]:
    """What stands out in this month, the points to watch first.

    While a statement is missing, the spending can only grow. So Sidon does not say "less than usual" then."""
    n = numbers(page, month)
    whole = not page.not_complete(month, spending=True)
    out: list[dict[str, str]] = []
    show = lambda v: money.show(abs(v), page.currency)  # noqa: E731

    def add(kind: str, icon: str, title: str, text: str) -> None:
        out.append({"kind": kind, "icon": icon, "title": title, "text": text})

    past = n["compared_with"]
    span = f"the {len(past)} months before" if len(past) > 1 else name(past[0]) if past else ""
    if len(past) > 1 and n["usual_spending"] > 0:
        step, part = n["more_than_usual"], n["more_than_usual_percent"]
        text = f"You spent {show(n['spending'])} in {name(month)}. The average of {span} is {show(n['usual_spending'])}."
        if abs(part) < 5 and whole:
            add("info", "\u2696\ufe0f", "Your spending is about the same as before", text)
        elif abs(part) >= 5 and (whole or step > 0):
            add("watch" if step > 0 else "good", "\U0001f6d2", f"You spent {show(step)} {'more' if step > 0 else 'less'} than usual", f"{text} The change is {abs(part)}%.")
        least = max(n["usual_spending"] * 3 // 100, 1)
        rows = sorted((c for c in n["categories"] if c["name"] != "Uncategorized" and abs(c["more_than_usual"]) >= max(least, c["usual"] // 5)), key=lambda c: -c["more_than_usual"])
        for c in [c for c in rows if c["more_than_usual"] > 0][:2]:
            add("watch", "\U0001f4c8", f"{c['name']}: {show(c['more_than_usual'])} more than usual",
                f"{show(c['amount'])} in {name(month)}. The average of {span} is {show(c['usual'])}.")  # fmt: skip
        for c in [c for c in reversed(rows) if c["more_than_usual"] < 0 and whole][:1]:
            add("good", "\U0001f4c9", f"{c['name']}: {show(c['more_than_usual'])} less than usual",
                f"{show(max(c['amount'], 0))} in {name(month)}. The average of {span} is {show(c['usual'])}.")  # fmt: skip
    if "kept_percent" in n and whole:
        before_it = n.get("usual_kept_percent", 0)
        usual = f" In {span}, you {'kept' if before_it >= 0 else 'spent more than you got, by'} {abs(before_it)}% of your income." if len(past) > 1 and "usual_kept_percent" in n else ""
        if n["kept"] >= 0:
            add("good" if n["kept_percent"] >= n.get("usual_kept_percent", 0) and usual else "info", "\U0001f4b0", f"You kept {n['kept_percent']}% of your income",
                f"That is {show(n['kept'])} of {show(n['income'])}.{usual}")  # fmt: skip
        else:
            add("watch", "\U0001f4b0", "You spent more than your income", f"The difference is {show(n['kept'])}.{usual}")
    out += _gone(page, month, show)
    out += _bills(page, month, past, show)
    out += _forecast(page, month, show)
    out += _cash(page, month, past, show)
    for d in sorted(n["debts"], key=lambda d: -d.get("limit_used_percent", 0)):
        if d.get("limit_used_percent", 0) >= 30:
            add("watch", "\U0001f4b3", f"{d['name']} uses {d['limit_used_percent']}% of its limit", f"You owe {show(d['owed'])}. The limit is {show(d['limit'])}.")
    out += _interest(n["debts"], show)
    p = n.get("portfolio") or {}
    if p.get("growth_this_month") or p.get("put_in_this_month"):
        up = p["growth_this_month"] >= 0
        add("good" if up else "info", "\U0001f331", f"Your investments {'grew' if up else 'lost'} {show(p['growth_this_month'])}",
            f"You put in {show(p['put_in_this_month'])} in {name(month)}." if p["put_in_this_month"] > 0 else
            f"You took out {show(p['put_in_this_month'])} in {name(month)}." if p["put_in_this_month"] < 0 else "The statements show no new money.")  # fmt: skip
    if big := max((x for x in _spent(page, month) if not _bill(page, x)), key=lambda x: -x["flow"], default=None):
        add("info", "\U0001f9fe", f"The largest purchase was {show(big['flow'])}", f"{page.shop(big)}, {big['category']}.")
    order = {"watch": 0, "good": 1, "info": 2}
    return sorted(out, key=lambda f: order[f["kind"]])


def _spent(page: Page, month: str) -> list[dict[str, Any]]:
    """What the user bought. Interest and fees have their own fact."""
    return [x for x in page.lines[month] if x["flow"] < 0 and x["category"] not in (*NOT_SPENT, "Fees and interest")]


def _bill(page: Page, line: dict[str, Any]) -> dict[str, Any] | None:
    return next((b for b in page.bills if b["match"].upper() in line["text"].upper()), None)


def _bills(page: Page, month: str, past: list[str], show: Any) -> list[dict[str, str]]:
    out = []
    for b in page.bills:
        times = regular.paid(page, b)
        now, usual = times.get(month, ("", 0))[1], average([times[m][1] for m in past if m in times])
        if not now and EVERY[b["every"]] >= 12 and not page.not_complete(month, spending=True):
            out.append({"kind": "watch", "icon": "\U0001f50d", "title": f"No payment for {b['name']}", "text": f"Sidon found no payment for this bill in {name(month)}."})
        elif len(past) > 1 and usual and now > usual * 1.15:
            out.append({"kind": "watch", "icon": "\U0001f4c8", "title": f"{b['name']} cost more than usual", "text": f"{show(now)} in {name(month)}. The average before is {show(usual)}."})
    gone = regular.stopped(page, month)
    for bill in gone[:2]:
        out.append({"kind": "info", "icon": "\U0001f50d", "title": f"No payment for {bill.name}",
                    "text": f"It came regularly until {day_name(bill.last)}, about {show(bill.usual)} each time. If you ended it, all is fine."})  # fmt: skip
    # The bills that come again, and that the user did not name.
    found = [b for b in regular.find(page, month) if b not in gone and of(b.last) == month]
    for bill in [b for b in found if b.new_price and b.amounts[-1] > b.new_price][:2]:
        out.append({"kind": "watch", "icon": "\U0001f4c8", "title": f"{bill.name} costs more now",
                    "text": f"{show(bill.amounts[-1])} on {day_name(bill.last)}. The payment before was {show(bill.new_price)}."})  # fmt: skip
    for bill in found[:2]:
        each = f"each {bill.every}" if bill.every != "two weeks" else "every 2 weeks"
        much = f"It takes about {show(bill.usual)} {each}." if bill.steady or bill.new_price else (
            f"It comes {each}, and the amount changes: from {show(min(bill.amounts[-6:]))} to {show(max(bill.amounts[-6:]))} in the last {len(bill.amounts[-6:])} payments.")  # fmt: skip
        out.append({"kind": "info", "icon": "\U0001f501", "title": f"{bill.name} looks like a regular bill", "text": f"{much} It is not in your list of bills. Tell your assistant to add it."})
    return out


def _forecast(page: Page, month: str, show: Any) -> list[dict[str, str]]:
    """Spending that Sidon did not expect, and a bill of a quarter or a year that comes in the next month."""
    out = []
    if (done := forecast.grade(page, month)) and done["outside"] > 0:
        said = forecast.expect(page, month) or {"past": []}
        steps = {c: v - average([page.flow(m)[1].get(c, 0) for m in said["past"]]) for c, v in page.flow(month)[1].items()}
        most = max(steps, key=lambda c: steps[c])
        out.append({"kind": "watch", "icon": "\U0001f52e", "title": f"{name(month)} cost {show(done['outside'])} more than the forecast allows",
                    "text": f"The forecast was {forecast.about(done['low'], page.currency)} to {forecast.about(done['high'], page.currency)}. {most} went up most: {show(steps[most])}."})  # fmt: skip
    if (coming := shift(month, 1)) >= page.now:
        for b in forecast.seldom(page, coming)[:2]:
            out.append({"kind": "info", "icon": "\U0001f5d3\ufe0f", "title": f"{b['name']} comes in {name(coming)}",
                        "text": f"The last payment was {show(b['amount'])} on {day_name(b['last'])}. It comes each {b['every']}."})  # fmt: skip
    return out


def _gone(page: Page, month: str, show: Any) -> list[dict[str, str]]:
    """Money that left, and no other account received it. It is not spending, so only the net worth shows that it is gone.

    The other half can come some days later. So Sidon waits until the statements of all accounts reach these days."""
    reach = min((day for i, day in page.reach.items() if not page.accounts[i].get("closed")), default="")
    found = sorted((x for x in page.lines[month] if x.get("alone") and x["flow"] < 0 and day_shift(x["date"], WAIT) <= reach), key=lambda x: x["flow"])
    # A deposit that the bank sent back did not leave: the same account shows the same amount again.
    again = [x for m in (shift(month, -1), month, shift(month, 1)) for x in page.lines.get(m, []) if x.get("alone") and x["flow"] > 0]
    for x in [x for x in found if re.search(BACK, x["text"], re.I)]:
        if twin := next((y for y in again if y["account"] == x["account"] and y["flow"] == -x["flow"] and days_apart(x["date"], y["date"]) <= WAIT), None):
            again.remove(twin)
            found.remove(x)
    if not found:
        return []
    what = found[0]["text"] + (f" and {len(found) - 1} more" if len(found) > 1 else "")
    return [{"kind": "watch", "icon": "\U0001f500", "title": f"{show(sum(x['flow'] for x in found))} left, and no other account shows it",
             "text": f"{what}. Tell your assistant where it went: what it paid for, or which account of yours has it now."}]  # fmt: skip


def cover(page: Page, month: str, past: list[str]) -> tuple[int, int, int] | None:
    """How long the money in the bank lasts: the money, what 1 month needs, and the payments of loans in it. These payments are not
    spending, but they need cash too."""
    seen = page.tracker["balances"].get(month, {})
    cash = sum(v["amount"] for i, v in seen.items() if page.accounts[i]["kind"] == "bank")
    loans = sum(a.get("details", {}).get("payment") or 0 for i, a in page.accounts.items() if i in seen and seen[i]["amount"] > 0 and is_liability(a) and a["kind"] != "card" and not a.get("closed"))
    whole = [m for m in [*past, month] if not page.not_complete(m, spending=True)]
    need = average([sum(page.flow(m)[1].values()) - _in_payments(page, m) for m in whole or [month]]) + loans
    return (cash, need, loans) if cash > 0 and need > 0 else None


def _cash(page: Page, month: str, past: list[str], show: Any) -> list[dict[str, str]]:
    if not (found := cover(page, month, past)):
        return []
    cash, need, loans = found
    long = cash / need
    kind = "watch" if long < 1 else "good" if long >= 3 else "info"
    also = " and the payments of your loans" if loans else ""
    return [{"kind": kind, "icon": "\U0001f3e6", "title": f"Your bank accounts cover {long:.1f} months", "text": f"They hold {show(cash)}. Your average spending{also} need {show(need)} each month." if loans else
             f"They hold {show(cash)}. Your average spending is {show(need)} each month."}]  # fmt: skip


def _in_payments(page: Page, month: str) -> int:
    """The interest and the escrow of the loans in the spending of a month. The payments of these loans hold them already."""
    known = {i for i, a in page.accounts.items() if a["kind"] != "card" and is_liability(a) and a.get("details", {}).get("payment") and not a.get("closed")}
    return -sum(x["flow"] for x in page.lines[month] if x.get("loan", x["account"]) in known and x["category"] not in NOT_SPENT)


def _interest(debts: list[dict[str, Any]], show: Any) -> list[dict[str, str]]:
    out = []
    cost = [d for d in debts if d.get("interest_each_month")]
    if cost:
        top = max(cost, key=lambda d: float(d["rate"]))
        high = f"The highest rate is {top['rate']}%, on {top['name']}." if len(cost) > 1 else f"The rate of {top['name']} is {top['rate']}%."
        out.append({"kind": "info", "icon": "\U0001f4c5", "title": f"Interest costs about {show(sum(d['interest_each_month'] for d in cost))} each month",
                    "text": f"{high} Sidon calculates this from the balances and the interest rates."})  # fmt: skip
    for d in debts:
        if d.get("ends") == "never":
            out.append({"kind": "watch", "icon": "\u26a0\ufe0f", "title": f"The payment for {d['name']} is too small", "text": f"{show(d['payment'])} each month is not more than the interest, so the debt does not go down."})
        elif d.get("ends"):
            out.append({"kind": "info", "icon": "\U0001f3c1", "title": f"{d['name']} ends in about {name(d['ends'])}", "text": f"This is an estimate: {show(d['payment'])} each month at {d['rate']}%, without a change."})
    return out


# Notes of the assistant.


def readable(page: Page, month: str) -> dict[str, Any]:
    """The numbers as text, for the assistant. A note can use all of them."""

    def text(value: Any, key: str = "") -> Any:
        if isinstance(value, dict):
            return {k: text(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [text(v, key) for v in value]
        if isinstance(value, bool) or not isinstance(value, int):
            return f"{value}%" if key == "rate" else value
        return f"{value}%" if key.endswith("percent") else money.show(value, page.currency)

    return text(numbers(page, month)) | {"facts": facts(page, month)}


def _found(text: str, currency: str) -> tuple[set[str], set[str]]:
    """The amounts and the percentages in a text, as digits."""
    parts = {p.rstrip("%").strip() for p in re.findall(r"\d[\d,]*(?:\.\d+)?\s?%", text)}
    rest = re.sub(r"\d[\d,]*(?:\.\d+)?\s?%", " ", text)
    sign = "|".join(re.escape(s) for s in {money.SYMBOLS.get(currency) or currency, currency})
    amounts = re.findall(rf"(?:{sign})\s?(\d[\d,]*(?:\.\d+)?)|(?<![\d.,])(\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+\.\d{{2}})(?![\d,])", rest)
    return {(a or b).replace(",", "") for a, b in amounts}, parts


def unknown(page: Page, month: str, text: str) -> list[str]:
    """The numbers in a text that Sidon does not know for this month. A whole number can stand for the exact one."""
    lines = " ".join(money.show(x["flow"], page.currency) for x in page.lines[month])
    bills = " ".join(money.show(b["amount"], page.currency) for b in page.bills)
    amounts, parts = _found(json.dumps(readable(page, month), ensure_ascii=False) + lines + " " + bills, page.currency)
    amounts |= {str(round(float(a))) for a in amounts} | {a.split(".")[0] for a in amounts}
    parts |= {str(round(float(p))) for p in parts}
    said, said_parts = _found(text, page.currency)
    return sorted(said - amounts) + sorted(f"{p}%" for p in said_parts - parts)


def save(home: Home, page: Page, month: str, notes: Any) -> None:
    """Replace the notes of a month. Everything is checked before anything is saved."""
    if month not in page.months:
        raise SidonError(f"Sidon has no numbers for {name(month)}.")
    if not isinstance(notes, list) or len(notes) > MOST:
        raise SidonError(f"Give a list with at most {MOST} notes, or [] to take them away.")
    ready = []
    for note in notes:
        if not isinstance(note, dict) or not {"kind", "title", "text"} <= set(note) or set(note) - {"kind", "title", "text", "state"}:
            raise SidonError('A note needs "kind", "title" and "text". A report needs "state" too.')
        row = {k: " ".join(str(v).split()) for k, v in note.items()}
        if row["kind"] not in KINDS or (row["kind"] == "report") != ("state" in row) or row.get("state", "done") not in STATES:
            raise SidonError(f'"kind" must be one of {", ".join(KINDS)}. Only a report has a "state": {", ".join(STATES)}.')
        if not 0 < len(row["title"]) <= 80 or not 0 < len(row["text"]) <= 400:
            raise SidonError("A title has at most 80 characters and a text has at most 400.")
        if wrong := unknown(page, month, f"{row['title']} {row['text']}"):
            raise SidonError(f"Sidon does not know these numbers for {name(month)}: {', '.join(wrong)}. Use only numbers from `sidon analysis {month}`.")
        ready.append(row)
    kept = home.load("analysis")
    home.save("analysis", {k: v for k, v in kept.items() if k != month} | ({month: ready} if ready else {}))


def notes(page: Page, month: str) -> tuple[list[dict[str, str]], int]:
    """The notes that are still true, and how many are not: their numbers changed."""
    all_of_them = page.notes.get(month, [])
    good = [n for n in all_of_them if not unknown(page, month, f"{n['title']} {n['text']}")]
    return good, len(all_of_them) - len(good)
