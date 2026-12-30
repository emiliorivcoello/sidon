# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""An entry of the ledger. An entry that does not balance cannot exist."""

from __future__ import annotations

from dataclasses import dataclass, field


class UnbalancedEntry(ValueError):
    pass


@dataclass(frozen=True)
class Posting:
    account: str
    units: int  # a debit is positive, a credit is negative


@dataclass
class Entry:
    day: str  # the day of the transaction: it decides the month of income and spending
    booked: str  # the day in the statement period: it decides the balance of the account
    text: str
    kind: str
    postings: tuple[Posting, ...]
    line: str = ""
    statement: str = ""
    flags: list[str] = field(default_factory=list)
    paired: bool = False  # the other half of this move is in the ledger too
    toward: str = ""  # the account of the user on the other side, if the user said it

    def __post_init__(self) -> None:
        self.check()

    @property
    def alone(self) -> bool:
        """A move of money that has no other half: it left or came in, and no other account shows it."""
        return self.kind == "move" and not self.paired and self.postings[0].units != 0

    def check(self) -> None:
        if len(self.postings) < 2:
            raise UnbalancedEntry(f"{self.day} {self.text!r} has fewer than two postings")
        total = sum(p.units for p in self.postings)
        if total:
            raise UnbalancedEntry(f"{self.day} {self.text!r} is out of balance by {total}")

    def move(self, old: str, new: str) -> None:
        """Send the postings of one ledger account to another one."""
        self.postings = tuple(Posting(new, p.units) if p.account == old else p for p in self.postings)
        self.check()

    def to_json(self) -> dict[str, object]:
        return {
            "day": self.day, "booked": self.booked, "text": self.text, "kind": self.kind,
            "line": self.line, "statement": self.statement, "flags": self.flags, "alone": self.alone,
            "postings": [[p.account, p.units] for p in self.postings],
        }  # fmt: skip
