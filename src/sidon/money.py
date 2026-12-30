# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Money is a whole number of the smallest unit of the currency. No fractions, no rounding drift."""

from __future__ import annotations

import math
import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal

#: Every currency in use (ISO 4217). A wrong code, such as YEN, gives wrong decimals.
CODES = frozenset(
    "AED AFN ALL AMD AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP BYN BZD CAD CDF CHF "
    "CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD HKD HNL "
    "HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD "
    "MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG "
    "QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD "
    "TWD TZS UAH UGX USD UYI UYU UZS VED VES VND VUV WST XAF XCD XCG XOF XPF YER ZAR ZMW ZWG".split()
)
NO_DECIMALS = {"BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW", "PYG", "RWF", "UGX",
               "UYI", "VND", "VUV", "XAF", "XOF", "XPF"}  # fmt: skip
THREE_DECIMALS = {"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"}
SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "INR": "₹", "KRW": "₩", "BRL": "R$",
           "MXN": "MX$", "CAD": "CA$", "AUD": "A$"}  # fmt: skip
#: The currencies that print each sign. An amount with the sign of another currency is refused.
SIGNS = {
    "$": "USD CAD AUD NZD MXN HKD SGD TWD ARS CLP COP UYU DOP CUP JMD TTD BBD BSD BZD BMD KYD XCD FJD GYD LRD NAD SBD SRD BND",
    "€": "EUR", "£": "GBP GIP FKP SHP EGP LBP SDG SSP SYP", "¥": "JPY CNY", "円": "JPY", "元": "CNY TWD HKD", "₹": "INR",
    "₩": "KRW KPW", "원": "KRW", "₽": "RUB", "₺": "TRY", "₪": "ILS", "₫": "VND", "₴": "UAH", "₱": "PHP", "฿": "THB",
    "₦": "NGN", "US$": "USD", "C$": "CAD NIO", "NZ$": "NZD", "HK$": "HKD", "S$": "SGD", "NT$": "TWD", "RD$": "DOP",
    "KR": "SEK NOK DKK ISK", "ZŁ": "PLN", "KČ": "CZK", "FT": "HUF", "LEI": "RON MDL", "ЛВ": "BGN", "DIN": "RSD", "FR": "CHF", "SFR": "CHF",
    "TL": "TRY", "RS": "INR PKR LKR NPR MUR", "RM": "MYR", "RP": "IDR", "R": "ZAR", "Q": "GTQ", "L": "HNL", "S/": "PEN", "B/": "PAB",
    "DH": "AED MAD", "DHS": "AED MAD", "SR": "SAR", "QR": "QAR", "KD": "KWD", "BD": "BHD", "JD": "JOD",
}  # fmt: skip
#: Marks for money in and money out. H and S are the German marks.
CREDIT, DEBIT = {"CR", "C", "H"}, {"DR", "DB", "D", "S"}

SHAPE = re.compile(r"(?P<before>\D*?)(?P<number>(?:(?<![^\W\d_])(?<!/)[.,])?\d(?:[\d., ']*\d)?[.,]?)(?P<after>\D*)")
PLAIN = str.maketrans({**dict.fromkeys(range(0x2010, 0x2016), "-"), 0x2212: "-", 0x2019: "'", 0x066B: ".", 0x066C: ","})


class NotMoney(ValueError):
    """The text is not an amount that Sidon can read with certainty."""


def decimals(currency: str) -> int:
    if currency in NO_DECIMALS:
        return 0
    return 3 if currency in THREE_DECIMALS else 2


def parse(text: str | int | float, currency: str, decimal: str | None = None, cr_means: str | None = None) -> int:
    """Read an amount. `decimal` is "." or ",". Without it, an unclear amount is an error.

    CR and DR mean opposite things on a bank account and on a card. `cr_means` is "plus" or "minus".
    """
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return _from_number(text, currency)
    if not isinstance(text, str):
        raise NotMoney(f"{text!r} is not an amount.")
    if decimal not in (None, ".", ","):
        raise NotMoney(f'The decimal mark is {decimal!r}. It must be "." or ",".')
    found = SHAPE.fullmatch(_plain(text))
    if not found:
        raise NotMoney(f"{text!r} is not an amount." if text.strip() else "The amount is empty.")
    mark = _mark(found, currency, text)
    value = _digits(found["number"], currency, decimal, text)
    negative = _negative(found["before"], found["after"], text)
    if not mark:
        return -value if negative else value
    if cr_means not in ("plus", "minus"):
        raise NotMoney(f'{text!r} has the mark {mark}. Set "cr_means" to "plus" or "minus" in the reader.')
    return value if (mark in CREDIT) == (cr_means == "plus") else -value


def _from_number(number: int | float, currency: str) -> int:
    if not math.isfinite(number) or abs(number) >= 1e15:
        raise NotMoney(f"{number!r} is not an amount.")
    exact = Decimal(str(number)) * 10 ** decimals(currency)
    units = int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    if abs(exact - units) > Decimal("0.0001"):
        raise NotMoney(f"{number!r} has more decimals than {currency} uses.")
    return units


def _plain(text: str) -> str:
    """One form for the digits, spaces, dashes and marks of every script."""
    if any(unicodedata.category(c) == "No" for c in text):
        raise NotMoney(f"{text!r} has a small number or a fraction in it.")
    out = unicodedata.normalize("NFKC", text).translate(PLAIN)
    out = "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in out if unicodedata.category(c) != "Cf")
    return " ".join(out.split())


def _mark(found: re.Match[str], currency: str, text: str) -> str:
    """The CR or DR mark, if there is one. Any other word or sign must belong to the currency."""
    mark = ""
    for side in ("before", "after"):
        for word in re.findall(r"[^\s()+-]+", found[side]):
            name = word.upper().rstrip(".")
            if name in ("CR", "DR", "DB") or (side == "after" and name in CREDIT | DEBIT and currency not in SIGNS.get(name, "")):
                if mark:
                    raise NotMoney(f"{text!r} has 2 marks.")
                mark = name
            elif not _is_sign(name, currency):
                raise NotMoney(f"{text!r} is not an amount in {currency}. Sidon does not expect {word!r} in it.")
    return mark


def _is_sign(name: str, currency: str) -> bool:
    if name in (currency, SYMBOLS.get(currency)):
        return True
    if name in SIGNS:
        return currency in SIGNS[name].split()
    return len(name) == 1 and unicodedata.category(name) == "Sc"


def _negative(before: str, after: str, text: str) -> bool:
    around = before + after
    brackets = before.count("(") == 1 and after.count(")") == 1
    if around.count("(") + around.count(")") != 2 * brackets or around.count("-") + around.count("+") + brackets > 1:
        raise NotMoney(f"{text!r} has more than one sign, or half a bracket.")
    return brackets or "-" in around


def _digits(number: str, currency: str, decimal: str | None, text: str) -> int:
    decimal = decimal or _guess_decimal(number, currency, text)
    whole, _, tail = number.partition(decimal)
    groups = set(re.findall(r"\D", whole))
    mark = re.escape(groups.pop()) if groups else ""
    grouped = rf"[1-9]\d{{0,2}}(?:{mark}\d{{3}})+|[1-9]\d?(?:{mark}\d{{2}})+{mark}\d{{3}}"
    if groups or re.search(r"\D", tail) or (mark and not re.fullmatch(grouped, whole)):
        raise NotMoney(f"The digits of {text!r} are not in normal groups.")
    whole, places = re.sub(r"\D", "", whole), decimals(currency)
    if len(whole) > 15:
        raise NotMoney(f"{text!r} is too long for an amount.")
    if tail[places:].strip("0"):
        raise NotMoney(f"{text!r} has more decimals than {currency} uses.")
    return int((whole or "0") + tail[:places].ljust(places, "0"))


def _guess_decimal(number: str, currency: str, text: str) -> str:
    marks = re.findall(r"[.,]", number)
    if len(set(marks)) == 2:
        return marks[-1]
    if not marks:
        return "."
    other = "," if marks[0] == "." else "."
    if len(marks) > 1:
        return other
    if not re.fullmatch(r"[1-9]\d{0,2}[.,]\d{3}", number):
        return marks[0]
    if decimals(currency) == 3:
        plain = re.sub(r"\D", "", number)
        raise NotMoney(f'{text!r} can be read in 2 ways. For the small amount, write {number}0. For the large amount, write {plain}. '
                       'In a reader, set "decimal" to the decimal mark.')  # fmt: skip
    return other


def show(units: int, currency: str, sign: bool = False) -> str:
    """Format an amount for people."""
    places = decimals(currency)
    whole, part = divmod(abs(units), 10**places)
    number = f"{whole:,}" + (f".{part:0{places}d}" if places else "")
    symbol = SYMBOLS.get(currency)
    text = f"{symbol}{number}" if symbol else f"{currency} {number}"
    if units < 0:
        return "\u2212" + text
    return "+" + text if sign and units else text


def whole(units: int, currency: str, sign: bool = False) -> str:
    """An amount for a card: the nearest whole number, without cents. The exact amount stays in the lists, the check of the 2 systems and the workbook."""
    places = decimals(currency)
    one = 10**places
    near = (abs(units) + one // 2) // one * one
    text = show(-near if units < 0 else near, currency, sign)
    return text[: -places - 1] if places else text
