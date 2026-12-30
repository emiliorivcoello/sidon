---
name: statement-reader
description: Build, test or fix a reader, so that Sidon can read the statements of a bank, card, loan or investment account. Use it when `./sidon sort` says "build" or "problem", when `./sidon read` gives a file the status "problem", when a bank changes its layout, for a scanned PDF or a photo, for a PDF with a password, for a file without a balance, or when one file holds 2 accounts.
---

# Build a statement reader

A reader is a small file, `my/readers/NAME.json`. It says where the dates, texts, amounts and balances are in one layout of one account.
Sidon accepts a statement only if **opening balance + all lines = closing balance**.

## Rules

- Never weaken the check. Never invent, change or leave out a line to make it pass. A difference means that the reader is wrong or that the
  file is not complete.
- The user does not see readers. Tell the user only: "I can read your card statements now. All 14 lines add up to the printed balance."
- One reader is for one account. 2 accounts of the same bank need 2 readers.
- `./sidon sort` builds most readers by itself. Run it first. Build a reader yourself only for a group with `"next": "build"`, or when the
  result of `sort` is wrong.

## Steps

1. Look at the file: `./sidon reader look my/inbox/FILE`. For a PDF, this is the text that Sidon sees.
2. Choose the type:
   - `csv` for CSV, TSV and TXT files with a header row. Start with `./sidon reader draft my/inbox/FILE`. Add `--debt` for a card or a loan.
     Answer each question in `unsure` with the file or the user. Then remove `unsure`, and add `account` and `detect`.
   - `pdf-text` when one row of text holds the full line, and the sign of each amount is clear.
   - `pdf-columns` when money in and money out are in separate columns. See the positions with
     `./sidon reader look my/inbox/FILE --positions`. It prints `left-right:word`. Amounts are aligned on the right, so give each column
     enough space on the left.
   - `python` only if the other types cannot describe the layout.
3. Write `my/readers/NAME.json`. `./sidon status` shows the account ids.
4. Test: `./sidon reader test my/inbox/FILE --reader NAME`. It saves nothing. `passed` must be `true`. It says `"not proven"` when the balance comes from the
   user and not from the file. Then do what `note` says before you go on.
5. Check it yourself against the file, also when it passed:
   - `opening` and `closing` are the printed balances.
   - `count` is the number of lines on the statement. Count them, or use the number that the bank prints.
   - The first line, the last line and one line from each section have the correct date, text and sign.
   - Payments, interest and fees have a hint (the word after the amount).
6. Test it with a second statement of the same account, if there is one. A short month and a month over New Year find the most errors.
7. Run `./sidon sort` to see that every file of the group has a reader now. Then run `./sidon read`. It reads the full inbox. The amounts in this output are whole numbers in the smallest unit (`61240` is 612.40).
8. If you changed a reader that was in use, run `./sidon check`. It reads every old statement again. It must pass. If the bank has a new
   layout, make a second reader with another name and leave the old one as it is.

## Signs

A line changes the balance that the statement prints. Plus means that this balance goes up.

| Account | Plus | Minus |
|---|---|---|
| Bank account, investment | Money in, interest earned | Money out, a payment, a fee |
| Card, loan, mortgage | A purchase, interest, a fee | A payment, a refund |

What the user owes is a positive balance.

An option with a wrong name, or an option of another type, stops the reader with a clear text.

## Options for all types

| Option | Meaning |
|---|---|
| `account` | The id of the account |
| `type` | `csv`, `pdf-text`, `pdf-columns` or `python` |
| `detect` | A list of texts. All of them must be in the file. Use the name of the bank and the title. If the user has 2 accounts with the same layout, add a text that only this account has, or use `number`. Never use a full account number. For a CSV, use the header row |
| `date_formats` | A list, such as `["%d/%m/%Y"]`, `["%b %d"]` or `["%d.%m.%y"]`. A PDF date without a year gets the year from the period. If day and month are not clear, find a day above 12 |
| `month_names` | The 12 month names that the file prints, for another language than English |
| `decimal` | `"."` or `","`. Always set it |
| `amount_means` | `"change"` (normal) or `"opposite"`, when the file prints every amount with the other sign. Example: a card file that shows a purchase as -20.00 |
| `balance_means` | `"opposite"`, when the file prints a debt as a negative balance |
| `hints` | A pattern on the text, and `transfer`, `payment`, `interest` or `fee`, such as `{"^interest": "interest", "fee$": "fee"}`. A payment between own accounts is not spending, so this matters |
| `shares_file` | `true` in the reader of each account, when 1 file holds 2 or more accounts |

## CSV

```json
{
 "account": "savings",
 "type": "csv",
 "detect": ["Date,Description,Amount,Balance"],
 "columns": {"date": "Date", "text": "Description", "amount": "Amount", "balance": "Balance"},
 "date_formats": ["%Y-%m-%d"],
 "decimal": ".",
 "amount_means": "change"
}
```

- `draft` adds the amounts from row to row, so it finds the balance column also when the bank gives it another name, such as "Left to pay". The test refuses a reader
  that overlooks this column.
- `columns`: `date`, `text`, and `amount`. If there are 2 amount columns, use `up` (raises the balance) and `down` instead of `amount`. On a
  card, purchases are `up`. You can add `posted` (the second date), `balance`, `type` and `currency`.
- `types`: what each word in the `type` column means. It can be a hint (`"payment"`), a direction (`"up"` or `"down"`), or both, such as
  `{"Payment": "down payment", "Purchase": "up", "Fee": "up fee"}` for a card.
- `skip_rows`: the number of rows before the header. `header`: `false` when there is no header. Then the columns are `column 1`, `column 2` and so on.
- `delimiter` and `encoding` (such as `"shift_jis"`): only when Sidon finds the wrong one.
- `ignore`: patterns for rows that are not lines, such as `["^Total"]`. Never use it for a real line.
- The file does not say which days it covers. Ask the user for the dates of the download. Then read the file alone, before the others:
  `./sidon read my/inbox/FILE --period 2031-06-01 2031-06-30`.

## PDF, one row for each line

```json
{
 "account": "juniper-card",
 "type": "pdf-text",
 "detect": ["Sample Juniper Card", "Billing period"],
 "date_formats": ["%b %d"],
 "period_formats": ["%b %d, %Y"],
 "decimal": ".",
 "period": "Billing period (?P<start>\\w+ \\d+, \\d{4}) - (?P<end>\\w+ \\d+, \\d{4})",
 "opening": "Previous balance (?P<amount>-?\\$[\\d,.]+)",
 "closing": "New balance (?P<amount>-?\\$[\\d,.]+)",
 "sections": [{"start": "^Transactions", "stop": "^End of transactions"}],
 "line": "^(?P<date>[A-Z][a-z]{2} \\d\\d) (?P<text>.+) (?P<amount>-?\\$[\\d,.]+)$",
 "hints": {"^payment": "payment", "^interest": "interest", "fee$": "fee"}
}
```

The patterns are Python regular expressions. In JSON, write each `\` two times.

- `period` needs the groups `start` and `end`. The end must have a year. `period_formats` is for a period with another date format than the lines.
- `days`: for a statement that prints only the last day and the number of days, such as `"Days in billing period: (?P<days>\\d+)"`. Then `period` needs
  only the group `end`. For a bill that prints only its own date, write `"days": "month"`. The bill then covers the month before this date.
- `near`: for a period without a year, such as "3/21 - 4/20". It is a pattern with the group `date` on another date of the file that has a year, such as
  `"Statement date (?P<date>\\S+)"`. `period_formats` needs the forms of both dates.
- `number`: the last 4 digits of the account number that the statement prints above its lines. If 2 accounts have the same 4, take more digits. The reader takes only files with this number. A number in a
  transfer does not count.
- `opening` and `closing` need the group `amount`. Take the sign, the brackets or a CR mark into the group. The first place in the file counts. If each page prints
  "Carried forward", start the pattern of `closing` with `(?s:.*)`. Then the last place counts.
- `line` needs the groups `date`, `text` and `amount`. You can add `posted` and `balance`. With `balance`, Sidon checks every line.
- `sections`: the parts of the statement that hold lines. Each part has `start` and `stop`. Add `"sign": -1` or `"sign": 1` when the title gives
  the sign, such as "Payments". Add `"hint"` when all its lines are of one kind. For only one part, you can use `start_after` and `stop_at`.
  A part whose rows look different can have its own `"line"`. `"no_date": true` is for interest or fees without a date: they count on the last day of the
  period. `"text"` puts a word before the text, such as `"Check"` for a part that prints only the numbers of the checks.
- `text_continues`: `true` when a long text goes on in the next row. Then `stop` must end the section before a page footer.
- `sign_from_balance`: `true` when the amounts have no sign, but each line has a balance. It needs `opening`.
- `totals`: `false` when the summary of the statement counts in another way than its lines. Use it only after you compared each line of the file with the page.
- `cr_means`: for amounts with CR or DR, also in a CSV. On a bank account, CR is `"plus"`. On a card, CR is `"minus"`.
- A statement without transactions has no `line`. Leave it out.

### Investments and retirement plans

```json
{
 "account": "investments",
 "type": "pdf-text",
 "detect": ["Specimen Lantern Invest", "Account summary"],
 "date_formats": ["%d/%m/%Y"],
 "decimal": ".",
 "period": "Account summary (?P<start>\\S+) to (?P<end>\\S+)",
 "opening": "Value at start (?P<amount>-?[\\d,.]+)",
 "closing": "Value at end (?P<amount>-?[\\d,.]+)",
 "line": "^(?P<date>\\d\\d/\\d\\d/\\d{4}) (?P<text>.+?) (?P<amount>-?[\\d,.]+)$",
 "hints": {"^contribution": "transfer"},
 "holdings": {"start": "^Your holdings", "stop": "^Total", "line": "^(?P<name>.+?) (?P<value>-?[\\d,.]+)$"}
}
```

- `holdings` is what the account holds on the last day. It fills the tab **Portfolio**. `line` needs the groups `name` and `value`. All values must add up to the
  closing value, so take the row for the cash too. If the statement prints no list, leave `holdings` out.
- Money that the user or the employer puts in, or that the user takes out, needs the hint `transfer`. All other changes of the value count as growth, so a missing hint
  makes the growth wrong.
- Many statements print only sums, such as "Contributions 500.00". Read these rows too: give their part `"no_date": true`, and they get the last day of the period. Do not
  read a sum of the year or a "Total" of rows that you read already. `money_out` is a pattern for rows that go out without a minus, such as `"withdrawal"`.
- A broker can print 1 table with purchases and deposits, and 2 columns for the amounts. Use `pdf-columns`, give the deposits, withdrawals, transfers and reversals the hint
  `transfer`, and add `"only": "transfer"`. Sidon still reads every row, and checks that they lead from the cash at the start to the cash at the end.
- If a statement prints the sum and also a list with days, read the list. A statement for 3 months has deposits in each of them.
- If `./sidon read` says that the summary prints another sum of new money, correct the reader. If it gives `look`, the statement talks about new money and the reader finds
  none. Look at the file. Correct the reader, take the statement back with `./sidon statements`, and read it again. If the row is about something else, add `"totals": false`.
- An investment has no check of its lines, because its value also moves without them. Compare each line with the statement yourself.

## PDF with columns

```json
{
 "account": "everyday-account",
 "type": "pdf-columns",
 "detect": ["Example Harbor Bank", "Everyday account statement"],
 "date_formats": ["%d/%m/%Y"],
 "decimal": ".",
 "period": "Statement period (?P<start>\\S+) to (?P<end>\\S+)",
 "opening": "Opening balance (?P<amount>-?[\\d,.]+)",
 "closing": "Closing balance (?P<amount>-?[\\d,.]+)",
 "sections": [{"start": "^Date Details", "stop": "^Closing balance"}],
 "columns": {"date": [40, 115], "text": [115, 340], "down": [340, 420], "up": [420, 500], "balance": [500, 600]}
}
```

- It has the same options as `pdf-text`, but `columns` replaces `line`. Each column has its left and right edge.
- A word belongs to the column that holds its middle. Names: `date`, `text`, `up` and `down` (or `amount`), and also `posted` and `balance`.
- `date_once_per_day`: `true` when only the first line of each day has a date.
- `row_tolerance`: the height in which words belong to one row. The normal value is 3.

## Python, the last resort

Write `my/readers/NAME.json` with `"type": "python"`, and `my/readers/NAME.py` with a function `read(path, currency)`. Take the balances
from the file. Never calculate the closing balance from the lines.

```json
{"account": "home-loan", "type": "python", "detect": ["Demo Fable Home Loans", "Loan statement"]}
```

```python
import re

from sidon import money
from sidon.readers.base import Line, ReadError, Statement
from sidon.readers.dates import parse_date
from sidon.readers.pdf_reader import page_texts

DAY = ["%d/%m/%Y"]


def read(path, currency):
    text = "\n".join(page_texts(path))
    period = re.search(r"Loan statement (\S+) to (\S+)", text)
    opening = re.search(r"Balance at start (\S+)", text)
    closing = re.search(r"Balance at end (\S+)", text)
    if not (period and opening and closing):
        raise ReadError("The period or a balance is not where the reader looks for it.")
    lines = []
    for day, what, amount in re.findall(r"(?m)^(\d\d/\d\d/\d{4}) (.+) (-?[\d,.]+)$", text):
        hint = "interest" if what.startswith("Interest") else "payment" if what.startswith("Payment") else ""
        lines.append(Line(parse_date(day, DAY), what, money.parse(amount, currency, "."), hint=hint))
    return Statement(parse_date(period[1], DAY), parse_date(period[2], DAY), lines,
                     money.parse(opening[1], currency, "."), money.parse(closing[1], currency, "."))
```

## When the test does not pass

| Message | What to do |
|---|---|
| The lines do not add up | Look at the difference. A line with this amount is missing. Half of it: one line has the wrong sign. Look for fees, interest and lines on the last page |
| Lines are missing on both sides | The summary of the statement prints larger totals than the lines. Look for a purchase and its refund, or a fee and its credit, in another part of the file or in another form. If every line is there and only the summary counts in another way, add `"totals": false` |
| The printed balance does not follow the amounts at a date | Look at the lines of this day |
| The "detect" texts do not find this file, or more than one reader fits | Make `detect` more exact. If 2 CSV files have the same header and nothing else, run `./sidon read my/inbox/FILE --account ID` for each file |
| Only 1 file does not add up, and the reader reads the other files of this layout | The file is wrong. The user asks the bank for a new one, or leaves it out |
| A loan does not add up | The statement often shows only the part of the payment that lowers the debt. Use the lines that change the printed balance |

## Special files

**No balance in the file.** Ask the user which balance the bank showed at the time of the download, on which day that was, and for the 2 dates of the
download. A balance from another moment can hold lines that the file does not have:
`./sidon read my/inbox/FILE --balance 1234.56 2031-06-30 --period 2031-06-01 2031-06-30`. `./sidon reader test my/inbox/FILE --reader NAME` takes the same 2 options. The check
then proves nothing about this file. So compare the number of lines and one total with the user. The next file proves it: its opening
balance must be equal to this balance.

**Installments.** Some cards count the full price of a phone from the first day, and also print a line for each part, such as "MONTHLY INSTALLMENT 25.00".
Then this line changes nothing. Compare the lines with the balance. If they are too high by exactly these lines, add their text to `ignore` in a CSV.

**A scan or a photo.** Sidon says "The PDF is a picture". You read the picture yourself.
1. Make pictures of the pages in `my/scan`, and look at each one:
   ```
   mkdir -p my/scan
   .venv/bin/python -c "import pdfplumber, sys; [p.to_image(resolution=200).save(f'my/scan/{n}.png') for n, p in enumerate(pdfplumber.open(sys.argv[1]).pages, 1)]" my/inbox/FILE
   ```
2. Write the lines into a CSV in `my/inbox`. The first row says where it comes from: `Typed from a scan: Everyday account`.
   The second row is the header: `Typed date,Typed text,Typed amount,Typed balance`. No file of a bank has this header. Write a balance only where the scan prints one. Never calculate it.
3. Make a `csv` reader with these `columns`, with `"skip_rows": 1` and `"detect": ["Typed from a scan: Everyday account"]`.
4. If the scan prints no balance on the first and the last line, use `--balance` with the printed closing balance, and `--period`. Then
   `opening` in the test must be equal to the printed opening balance. If it is not, you read a number wrong. Look again.
5. If you cannot read a number, ask the user. After the CSV is read, take the PDF out: `./sidon setup answer '{"leave_out": ["FILE"]}'`.
   Delete `my/scan`.

**A PDF with a password.** Never ask for this password. Say: "Open the file, choose Print, and save it as a new PDF. Give me the new file."

**2 accounts in one PDF.** Make one reader for each account, with its own `sections`, `opening` and `closing`. Give each of them `"shares_file": true`. The `detect`
texts can be the same. Then `./sidon read` reads the file 1 time for each account.

**2 cards with the same layout.** Each reader needs a text in `detect` that the other statement does not have. If there is none, name the account for each file:
`./sidon sort --account ID FILE FILE`, or `./sidon read my/inbox/FILE --account ID`.

**An Excel, OFX or Word file.** Ask for a PDF or a CSV file.

**Read an accepted file again.** `./sidon statements` lists the statements with their ids. `./sidon statements --take-back ID` takes 1 out and puts its file in the inbox
again. Repair the reader, or choose the correct account or dates. Then read the file again.
