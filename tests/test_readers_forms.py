# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""Whole statements in forms that are hard to read: a long summary, 2 blocks side by side, a payment slip, notes between the
rows. Sidon must make a reader for each of them without help. Every name, number and amount is invented."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_readers_build import build, read, short

from sidon import intake, setup_flow, sorting
from sidon.demo import pdf
from sidon.readers import auto, pdf_reader

OTHER = "0" * 4 + "8" * 5 + "6789"
LONG = "0" * 4 + "7" * 5 + "4321"  # An invented account number.


def make(path: Path, *pages: str) -> Path:
    """Each text is a page. "|" starts the next column, at the place after the "@": "Total|@400 5.00"."""
    rows = []
    for page in pages:
        mine = []
        for row in page.strip("\n").splitlines():
            first, *more = row.strip().split("|")
            mine.append([(50, first)] + [(int(at[1:]), text) for m in more for at, _, text in [m.partition(" ")]])
        assert len(mine) <= 44
        rows += mine + [[]] * (44 - len(mine))
    pdf(path, rows)
    return path


SLIP = """
Payment slip
SAM SAMPLE Write your account number on each payment.
12 DEMO ROAD Send it to Example Harbor.
FABLE TOWN Payment Due Date
05/14/31
New Balance
$226.50
Minimum Payment Due
Example Harbor Address
$30.00
"""

APP_CARD = ("""
Sam Sample Demo Loop Card
sam@example.com Mar 9 \u2013 Apr 8, 2031
New balance as of Apr 8, 2031 Balance breakdown
$88.50 Previous balance $20.00
Payments and credits -$120.00
Purchases $186.25
Interest charged $2.25
Minimum payment due Payment information
$25.00 Go to the Demo app to schedule payments, set
up autopay, or view your payment history.
Payment due by Account summary
Apr 30, 2031 Credit limit $3,000.00
Available credit $2,911.50
""", """
Sam Sample Demo Loop Card
sam@example.com Mar 9 \u2013 Apr 8, 2031
Payments and credits
Date Description Amount
Mar 21, 2031 WEB PAYMENT -$20.00
Apr 3, 2031 WEB PAYMENT -$100.00
Total payments and credits in this period -$120.00
Transactions
Date Description Amount
Mar 8, 2031 DEMO NOODLE BAR 0000123 12 DEMO ROAD $55.25
FABLE TOWN 40001 011 222
Mar 9, 2031 SAMPLE LODGING 34 Sample Plaza Shelby 40002 $90.00
011 222
The Demo Loop Card comes from Example Harbor, Inc. Page 2 of 6
""", """
Sam Sample Demo Loop Card
sam@example.com Mar 9 \u2013 Apr 8, 2031
Mar 14, 2031 EXAMPLE LAUNDRY 1234 56 W SAMPLE ST $41.00
SHELBY 400021234 022 333
Total new charges in this period $186.25
""", """
Sam Sample Demo Loop Card
sam@example.com Mar 9 \u2013 Apr 8, 2031
Fees
Date Description Amount
- $0.00
Total fees charged in this period $0.00
Interest charged
Date Description Amount
Apr 8, 2031 INTEREST CHARGES $2.25
Total interest for this period $2.25
Year-to-date summary Amount
Total fees charged in 2031 $0.00
Total interest charged in 2031 $9.75
""")
APP_LINES = [("03-21", -2000), ("04-03", -10000), ("03-08", 5525), ("03-09", 9000), ("03-14", 4100), ("04-08", 225)]

LOAN_TABLE = (f"""
Personal Loan Account Information
Demo Fable Lending Personal Loan
Statement Date 04/16/2031
P.O. Box 42
Account Number EX-{LONG}
Loan Status In Repayment
Loan Balance $19,320.00
Accrued Interest1 $310.00
Interest Rate 15.00%
Scheduled Monthly
$900.00
Payment
Past Due Amount $0.00
Payment Due $900.00
Payment Due Date 05/01/2031
Account Activity
3/16 \u2013 4/15 YTD Lifetime
Starting Balance|@270 $20,000.00|@380 $20,000.00|@490 $20,000.00
Scheduled principal payments|@270 $600.00|@380 $600.00|@490 $600.00
Scheduled interest payments|@270 $300.00|@380 $300.00|@490 $300.00
Additional principal applied|@270 $80.00|@380 $80.00|@490 $80.00
Fees|@270 $0.00|@380 $0.00|@490 $0.00
Ending balance|@270 $19,320.00|@380 $19,320.00|@490 $19,320.00
Interest rate offer is no longer available
Transaction Activity 3/16 \u2013 4/15
Principal|@380 Interest|@490 Total
03/29/2031 Scheduled Payment|@270 $480.00|@380 $200.00|@490 $680.00
04/09/2031 Scheduled Payment|@270 $200.00|@380 $100.00|@490 $300.00
1 Accrued interest is the interest until the statement date and the interest that will follow at the current
rate through the next payment due date.
""", f"""
Demo Fable Lending Personal Loan Account Number: EX-{LONG}
P.O. Box 42 Amount Due
Shelby, EX 40000-1234 Due by 05/01/2031 $900.00
""")

LOAN_BILL = ("""
Example Harbor Personal Loans
Prepared for
SAM SAMPLE
Account Ending 2-34567
Invoice Date 04/17/31
Next Invoice Date 05/17/31
Payment Information
Outstanding Loan Balance $9,650.00
Monthly Payment Due $450.00
Payment Due Date 05/11/31
Account Summary
Previous Outstanding Loan Balance $10,000.00
Less Payments/Credits $450.00
Plus Loan Disbursements $0.00
Plus Interest Charges $100.00
Plus Fees $0.00
Equals Outstanding Loan Balance $9,650.00
Original Loan Amount $12,000.00
""", """
Payments and Credits Summary
Category Total
Payments -$450.00
Credits $0.00
Total Payments and Credits -$450.00
Payments Details
*The day when the payment arrived
Date Description Amount
04/06/31* Payment Received - Thank You -$450.00
Fees
Total Fees for this Period $0.00
Interest Charges
Date Description Amount
04/17/31 Interest Charge $100.00
Total Interest Charges for this Period $100.00
""", SLIP.replace("New Balance", "Outstanding Loan Balance").replace("$226.50", "$9,650.00"))

TRAVEL_CARD = ("""
Example Harbor Travel Card
Prepared for
SAM SAMPLE
Account Ending 1-23456
Closing Date 04/19/31
New Balance $226.50
Minimum Payment Due $30.00
Payment Due Date 05/14/31
Account Summary
Previous Balance $500.00
Less Payments/Credits $450.00
Plus New Charges $176.50
Plus Fees $0.00
Plus I nterest Charged $0.00
Equals N ew Balance $226.50
""", """
Payments and Credits Summary
Category Account Details Total
Payments -$450.00
Credits SAM SAMPLE 1-23456 $0.00
Total Payments and Credits -$450.00
Payments Details
*The day when the payment arrived
SAM SAMPLE
Card Ending 1-23456
Date Description Amount
03/29/31* MOBILE PAYMENT - THANK YOU -$450.00
New Charges Summary
Category Account Details Total
Total New Charges $176.50
New Charges Details
SAM SAMPLE
Card Ending 1-23456
Date Description Amount
03/21/31 DEMO AIR FABLE TOWN $15.00
DEMO AIR
From: FABLE TOWN INTL To: SHELBY INTL Class: 00
Ticket Number: 001 Date of Departure: 06/16
Document Type: ADDITIONAL COLLECTION
03/24/31 HARBOR CLUB SHELBY EX $161.50
Fees
Total Fees for this Period $0.00
Interest Charged
Total Interest Charged for this Period $0.00
Days in Billing Period: 31
""", SLIP)

TWO_BALANCES = ("""
Example Harbor Travel Card
Account Ending 1-23456
Closing Date 04/19/31
New Balance $226.50
Minimum Payment Due $30.00
Payment Due Date 05/14/31
Account Summary
Pay Now
Previous Balance $0.00
Less Payments/Credits $0.00
Plus New Charges $0.00
Plus Fees $0.00
Equals New Balance $0.00
Pay Later and/or Cash
Previous Balance $500.00
Less Payments/Credits $462.00
Plus New Pay Later Charges $188.50
Plus Fees $0.00
Plus Interest Charged $0.00
Equals New Balance $226.50
Minimum Due $30.00
""", """
Account Total
Previous Balance $500.00
Less Payments/Credits $462.00
Plus New Charges $188.50
Plus Interest Charged $0.00
Equals New Balance $226.50
""", """
Payments Details
Date Description Type Amount
03/29/31* MOBILE PAYMENT - THANK YOU|@540 -$450.00
Credits Details
Date Description Type Amount
03/27/31 Demo Video Credit|@386 Pay Later|@540 -$12.00
DEMO VIDEO|@386 and/or Cash
New Charges Summary
Category Account Details Pay Now Pay Later Total
Total New Charges $0.00 $188.50 $188.50
New Charges Details
Date Description Type Foreign Spend Amount
03/21/31 DEMO RIDE HELP.EXAMPLE.COM|@386 Pay Later|@480 60.00|@540 $43.50
5EXAMPLE|@386 and/or Cash|@440 Sample Dollars
03/22/31 HARBOR DINER HARBOR DINER SHELBY EX|@386 Pay Later|@540 $25.00
5550100|@386 and/or Cash
""", """
Date Description Type Foreign Spend Amount
03/24/31 SAMPLE SKIN CARE SHELBY EX|@386 Pay Later|@480 165.00|@540 $120.00
INFO@EXAMPLE.COM|@386 and/or Cash|@440 Sample Dollars
Fees
Total Fees for this Period $0.00
Interest Charged
Total Interest Charged for this Period $0.00
Interest Charge Calculation
Days in Billing Period: 31
""", SLIP)

STORE_CARD = ("""
Statement
Demo Store Card Customer
Sam Sample, sam@example.com Apr 1 \u2014 Apr 30, 2031
Your April Balance Minimum Payment
as of Apr 30, 2031 Payment Due Due By
$150.00 $70.00 May 31, 2031
Previous Monthly Balance $80.00
as of Mar 31, 2031
Previous Total Balance $580.00
as of Mar 31, 2031
Total Balance $543.80
as of Apr 30, 2031
Your total balance reflects all remaining
Demo Store Card Installments, in addition to
your April Balance.
""", """
Statement
Demo Store Card Customer
Sam Sample, sam@example.com Apr 1 \u2014 Apr 30, 2031
Payments
Date Description Amount
04/30/2031 Internet transfer from account ending in 6789 -$80.00
Total payments for this period -$80.00
Transactions
Date Description Cash Reward Amount
04/01/2031 EXAMPLE.COM/BILL ONE DEMO WAY SHELBY 40001 EX 3% $0.26 $8.50
04/02/2031 demoticketsonline Shelby 400002 SHEXAM 1% $0.40 $40.00
""", """
Statement
Demo Store Card Customer
Sam Sample, sam@example.com Apr 1 \u2014 Apr 30, 2031
Transactions
Date Description Cash Reward Amount
04/29/2031 45 SAMPLE AVE CONVENIENC45 SAMPLE AVE SHELBY 40002 EX 2% $0.10 $5.00
04/29/2031 DEMO STORE #R001 9 Example Avenue SHELBY 40002 EX (RETURN) -$10.00
Cash Reward Adjustment -3% $0.30
Total Cash Reward this month $0.46
Total charges, credits and returns $43.80
If you have a Demo phone, you can check to see your collected Cash balance through the Demo app.
""", """
Demo Store Card Installments
Dates Description Cash Reward Amounts
01/09/2031 Demo Store SHELBY EX $600.00
TRANSACTION #a1b2c3
This month's installment: $50.00
Final installment: Jan 31, 2032
Total financed $600.00
Total payments and credits $200.00
Total remaining $400.00
Interest Charged
\u2014 $0.00
Total interest for this month $0.00
""")


CARDS_AND_LOANS = {
    "app card": (APP_CARD, "2031-03-09", APP_LINES),
    "loan with a table": (LOAN_TABLE, "2031-03-16", [("03-29", -48000), ("04-09", -20000)]),
    "loan bill": (LOAN_BILL, "2031-03-18", [("04-06", -45000), ("04-17", 10000)]),
    "travel card": (TRAVEL_CARD, "2031-03-20", [("03-29", -45000), ("03-21", 1500), ("03-24", 16150)]),
    "card with 2 balances": (TWO_BALANCES, "2031-03-20", [("03-29", -45000), ("03-27", -1200), ("03-21", 4350), ("03-22", 2500), ("03-24", 12000)]),
    "store card": (STORE_CARD, "2031-04-01", [("04-30", -8000), ("04-01", 850), ("04-02", 4000), ("04-29", 500), ("04-29", -1000), ("04-30", 30)]),
}


@pytest.mark.parametrize("name", CARDS_AND_LOANS)
def test_a_card_or_a_loan(tmp_path, name):
    pages, start, lines = CARDS_AND_LOANS[name]
    found = read(make(tmp_path / "a.pdf", *pages), debt=True)
    assert found.start == start and [(d, c) for d, c, _ in short(found)] == lines


CHECKING = (f"""
{LONG}
CUSTOMER SERVICE INFORMATION
March 12, 2031throughApril 14, 2031
Example Harbor Bank
Account Number:
P O Box 42
Shelby, EX 40000-1234
Service Center: 1-800-555-0100
SAM SAMPLE International Calls: 1-800-555-0102
12 DEMO ROAD We take relay calls
SHELBY EX40000-1234
*start*summary
Example Everyday
CHECKING SUMMARY
AMOUNT
Beginning Balance $1,000.00
Deposits and Additions 800.00
Debit Card Withdrawals -60.00
Electronic Withdrawals -240.00
Ending Balance $1,500.00
*end*summary
*start*transaction detail
TRANSACTION DETAIL
DATE DESCRIPTION AMOUNT BALANCE
Beginning Balance $1,000.00
03/12 Demo Pay Cashout ID: 100 300.00 1,300.00
03/13 Online Transfer To Sav ...6789 Transaction#: 100 -20.00 1,280.00
03/21 03/20 Card Purchase Example Foods Shelby EX Card 1234 -60.00 1,220.00
*end*transac0tion detail3/26 Demo Fund Debits 100 -10.00 1,210.00
03/28 Demo Labs Inc 100 500.00 1,710.00
Page of
1 4
""", f"""
March 12, 2031throughApril 14, 2031
Account Number:
{LONG}
*start*transaction detail
(continued)
TRANSACTION DETAIL
DATE DESCRIPTION AMOUNT BALANCE
04/02 Sample Travel M1234 -210.00 1,500.00
Ending Balance $1,500.00
*end*transaction detail
""")
SAVINGS = tuple(page.replace("Beginning Balance $1,000.00", "Beginning Balance $500.00").replace("CHECKING", "SAVINGS").replace(LONG, OTHER) for page in (f"\n{LONG}\nCUSTOMER SERVICE INFORMATION" + CHECKING[0].split("INFORMATION")[1].split("*start*summary")[0] + """*start*summary
Example Savings
CHECKING SUMMARY
AMOUNT
Beginning Balance $1,000.00
Deposits and Additions 120.08
Electronic Withdrawals -100.02
Ending Balance $520.06
Interest Paid This Period $0.08
*end*summaIrynterest Paid Year-to-Date $0.30
*start*transaction detail
TRANSACTION DETAIL
DATE DESCRIPTION AMOUNT BALANCE
Beginning Balance $1,000.00
03/25 Online Transfer From Chk ...4321 Transaction#: 105 120.00 620.00
04/08 04/07 Online Transfer To Chk ...4321 Transaction#: 106 -100.00 520.00
04/14 Interest Payment 0.08 520.08
04/14 Tax on Interest -0.02 520.06
Ending Balance $520.06
""", CHECKING[1].split("*start*")[0]))


def test_a_mark_that_lies_on_a_date(tmp_path):
    """The bank hides "*end*transaction detail" on the first digit of 03/26, so the page has "transac0tion detail3/26"."""
    found = read(make(tmp_path / "a.pdf", *CHECKING))
    assert (found.start, found.end) == ("2031-03-12", "2031-04-14")
    assert short(found)[3] == ("03-26", -1000, "Demo Fund Debits 100") and [c for _, c, _ in short(found)] == [30000, -2000, -6000, -1000, 50000, -21000]


def test_a_mark_that_lies_on_a_word(tmp_path):
    """The mark "*end*summary" lies on the I of "Interest"."""
    path = make(tmp_path / "a.pdf", *SAVINGS)
    assert "Interest Paid Year-to-Date $0.30" in pdf_reader.page_texts(path)[0].splitlines()
    assert [c for _, c, _ in short(read(path))] == [12000, -10000, 8, -2]


def test_2_accounts_with_the_same_words(home):
    """Only the number is different. It stands alone in the first row, and below its label on the next page."""
    home.save("settings", home.settings | {"currency": "USD", "time_zone": "UTC"})
    setup_flow.add_accounts(home, "bank", [{"name": "Checking", "institution": "Example Harbor", "type": "checking", "number": "4321"},
                                           {"name": "Savings", "institution": "Example Harbor", "type": "savings", "number": "6789"}])  # fmt: skip
    make(home.inbox / "a.pdf", *CHECKING)
    make(home.inbox / "b.pdf", *SAVINGS)
    assert {r["account"]: r["next"] for r in sorting.sort(home)} == {"checking": "read", "savings": "read"}
    assert {x["file"]: (x["account"], x["status"]) for x in intake.read_inbox(home)} == {"a.pdf": ("checking", "added"), "b.pdf": ("savings", "added")}


BROKER = ("""
100 Example Parkway, Shelby, EX 40000 Page 1 of 13
help@example.com 04/01/2031 to 04/30/2031
Individual Account #:*****6789
Account Summary Opening Balance Closing Balance
Net Account Balance $20.00 $5.00
Cash and Cash Equivalents
Total Securities $400.00 $630.00 0.79%
Portfolio Value $420.00 $635.00
99.21%
Income and Expense Summary This Period Year to Date
Dividends $0.00 $1.50
""", """
Account Activity
Description Symbol Type Transaction Date Qty Price Debit Credit
Example Fund DEMO Buy 04/01/2031 0.100000 $150.00000 $15.00
Web Deposit 04/02/2031 $230.00
Total Funds Paid and Received $245.00 $230.00
""")
PLAN = ("""
SAM SAMPLE Statement Period: 04/01/2031 - 06/30/2031
What is my account balance?
$2,115.00 Phone: 1-800-555-0100
Employee Employer Total
Balance as of March 31, 2031 $1,000.00 $0.00 $1,000.00
Payroll Contributions 800.00 200.00 1,000.00
Change in Value 112.00 3.00 115.00
Balance as of June 30, 2031 $1,912.00 $203.00 $2,115.00
Vested Balance as of June 30, 2031 $1,912.00 $0.00 $1,912.00
""",)


@pytest.mark.parametrize("pages, ends", [(BROKER, (42_000, 63_500)), (PLAN, (100_000, 211_500))])
def test_the_2_values_of_an_investment(tmp_path, pages, ends):
    path = make(tmp_path / "a.pdf", *pages)
    spec = auto.build([path], "USD", "2031-07-20", False, True)
    found = pdf_reader.read(path, spec, "USD")
    assert (found.opening, found.closing) == ends


@pytest.mark.parametrize("name", CARDS_AND_LOANS)
def test_a_wrong_cent_gives_no_reader(tmp_path, name):
    """The balances prove each reader. If a row is not right, Sidon makes none."""
    pages, *_ = CARDS_AND_LOANS[name]
    wrong = {"app card": "$55.25", "loan with a table": "$480.00", "loan bill": "-$450.00", "travel card": "$161.50", "card with 2 balances": "$120.00", "store card": "$40.00"}[name]
    *before, last = "\f".join(pages).split(wrong)
    path = make(tmp_path / "a.pdf", *(wrong.join(before) + wrong[:-1] + "7" + last).split("\f"))
    assert build(path, debt=True) is None
