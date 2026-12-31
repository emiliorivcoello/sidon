---
name: reconcile
description: Find and explain each difference between the 2 systems of Sidon (the tracker and the double-entry ledger), propose a fix with a test, and repeat until nothing is open. Use it when `open` in a refresh or a close is not empty, when a difference says ERROR, when a system failed, or when the user says that a number is wrong.
---

# Reconcile the 2 systems

Sidon calculates everything 2 times, in 2 independent ways:

- The **tracker** takes the last balance that a statement prints, and adds up the lines of each month by category.
- The **ledger** (`books`) starts with the approved balance and adds every line, with double entries.

Neither one sees the results of the other. If both agree, the number is very likely correct. If they do not agree, one of them shows a mistake that
nobody saw before. Tell this to the user when the first difference comes.

**Never force the numbers to agree.** Do not edit results in `my/data/`. Do not change a starting balance, type a balance or add a line only
to make a difference go away. An open difference is better than a wrong number.

## 1. Look

Run `./sidon refresh`. If a system says `failed`, read `errors`, repair the cause and run it again. Then run `./sidon differences`. Each entry has `why`:

| `why` | Meaning | What to do |
|---|---|---|
| `timing` | Both are correct. 2 files show the same line with different dates, so each system counts it in another month | Nothing. Explain it in one sentence |
| `missing data` | A statement is missing. `text` has the dates | Look first if a file in Sidon covers these dates already. If not, ask the user for the file |
| `error` | The cause is not known yet | Investigate |

An entry with `cause` comes from another entry. Work on that one first.

## 2. Investigate an error

Look at the statement itself, not only at the results. `./sidon statements ACCOUNT` lists the statements with their dates and balances.
`./sidon review --lines` shows single lines. See the text of a file with `./sidon reader look my/statements/ACCOUNT/FILE`.

| The id starts with | Look at |
|---|---|
| `break-` | 2 statements do not join. Compare the printed balances in both files. Usual causes: a wrong reader, 2 accounts in one, a wrong balance that the user typed, a wrong starting balance |
| `tip-` | A question about 1 bill, see below |
| `line-` | The systems treat one line in different ways, or only one of them counts it. Is it a transfer, a purchase, or the same line in 2 files? |
| `balance-` | A part of a balance has no explanation. Look at the lines of this month, and for files with dates that overlap |
| `growth-` | The systems see another growth of an investment. Usual cause: money that the user put in has no `transfer` in the reader, or a line is in 2 files |
| `half-` | Only one system finds the other half of a transfer. Look first at another difference with the same amount. If there is none, go to step 5 |
| `change-`, `total-` or `ledger` | Probably a mistake in Sidon. Go to step 5 |

**A bill with a tip.** A CSV file from the evening shows a dinner for 40.00, and the next file shows 48.00. Read the question in `text` to the user, and never answer it
yourself: 2 real purchases can look the same. `./sidon bill` lists these questions.

- 1 bill: `./sidon bill ID one`. Only the larger amount counts.
- 2 bills: `./sidon bill ID two`. Both count.
- A `break-` entry with `bills` says that a tip is perhaps in no file. Ask for the final amount of the bill: `./sidon bill ID 48.00`. The id is in `bills`.
- A wrong answer: `./sidon bill ID forget`. Then run `./sidon refresh`, and Sidon asks again.

## 3. Propose a fix and ask

Look at `./sidon decision` first: the user can have decided the same point before. After the fix, add the new decision with the same command.

Tell the user in plain words: what the line or the balance is, what each system says, what you think is correct and why, and what changes after the
fix. Then ask for approval. One difference at a time.

- **A line:** after the user agrees, run `./sidon differences --approve ID CATEGORY`. `choices` shows the usual answers. `Duplicate` means that the same
  transaction is in 2 files. Say `Duplicate` only when you saw both. Sidon saves the choice in `my/rules.json` and a test for it in `my/tests/`.
  Both systems run again.
- **A reader:** repair it with the skill `statement-reader`. The test is `./sidon check`: it reads every statement again.
- **A file that is in the wrong account or was read in a wrong way:** `./sidon statements --take-back ID` puts it in the inbox again. Then sort and read it again.
- **The category of a line:** `./sidon rule`, as in "Categories" in the skill `monthly-update`.
- **A typed or a starting balance:** correct it only with a statement or the bank's site as proof. Then `./sidon setup` shows a new starting balance, and the user approves it.
  - An account without statements: `./sidon balance ID 265000.00 2031-06-30`.
  - The starting balance: `./sidon account ID start 1200.00 2031-05-31`.
  - The balance that the user typed for a CSV file: `./sidon statements --take-back ID`, and then `./sidon read my/inbox/FILE --balance 1200.00 2031-06-30` with the same `--period` as before.

## 4. Repeat

Look at `open` in the new result. Continue until it is empty. Then run `./sidon check`. It must say `"passed": true`.

If an approved choice does not remove the difference, or makes a new one, take it back: remove the line from `lines` in `my/rules.json` and the
file with the same id from `my/tests/`. Then go to step 5.

If the user wants to stop, leave the difference open. The dashboard shows it. Write in `my/notes.md` what you know.

## 5. If the cause is a mistake in Sidon

Do not edit `src/`. Do not hide the difference.

1. Find the smallest example that shows the mistake. Use invented names and numbers.
2. Write a text with: the version (`./sidon --version`), what you did, what you expected, what happened, and the invented example. Remove names, banks,
   amounts, dates, account ids and file names of the user.
3. Show the text to the user. The user decides about sending it. If the answer is yes, use the skill `propose-improvement`. Never send it without a clear yes.
4. The difference stays open until an update repairs it.
