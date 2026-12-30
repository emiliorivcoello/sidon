---
name: monthly-update
description: The monthly work with Sidon, from new statements to a closed month with an explained result. Use it when the user brings new statements or balances, says "monthly update", "new month" or "close the month", asks to sort spending into categories, wants notes in the Analysis tab, or when Sidon warns that a month is not closed.
---

# Monthly update

Do the start of the session from `AGENTS.md` first. Read `./sidon decision`: it lists what the user decided before, with the date. Do not ask about these points again. The month is the last calendar month that is over, unless the user says another one.
A good day is about 20 days after the end of the month, because then most statements are there.

## 1. Ask for the files

`./sidon status` shows the accounts and what is `missing`. Read each line of `missing` to the user. Sidon knows how often each account gets a statement, so
it names an account when its statement is 7 days late. Ask for everything in one short list:

- The new statements of all accounts with the source `statements`, in 1 place. The order and the file names do not matter. A statement period of a card
  often ends in the middle of a month. Then the month is complete only with the next statement.
- The value of each `manual` account on the last day of the month.

On a computer, the files go in `my/inbox`. Open this folder for the user. In a cloud session, the user attaches them in the chat and you copy them to
`my/inbox`.

## 2. Sort and read them

1. Run `./sidon sort`. Most files have `"next": "read"`, because Sidon knows the layout from the setup. For `ask`, `new`, `build` and `problem`, follow
   "Step 6: sort and read" in the skill `setup`.
2. Read a CSV file alone and first, with the dates that the user chose for the download:
   `./sidon read my/inbox/FILE --period 2031-06-01 2031-06-30`. The dates must start on the day after the last file and must not overlap with it.
   If the file has no column with the balance, ask which balance the bank showed at the time of the download too, and add
   `--balance 1234.56 2031-06-30`. A bill of the last days can still get its tip. Sidon takes the final amount from the next file, or it asks.
3. Run `./sidon read`. The status of each file is `added`, `known` (Sidon has it already) or `problem`. For a problem, use the skill
   `statement-reader`. Read `missing` too: a gap in the dates means that a file is not there. If a statement is older than the starting balance, its lines
   do not count. Tell the user: "I can count the earlier months too. Then you approve an earlier starting balance." If the user says yes, run the command in
   the text and then `./sidon setup`. If not, save the start that the user wants: `./sidon account ID start 900.00 2031-07-20`, and then `./sidon setup`.

A file went to the wrong account? `./sidon statements` shows the ids. `./sidon statements --take-back ID` puts the file in the inbox again.

## 3. Save the balances of the manual accounts

`./sidon balance home 265000.00 2031-06-30`. Use the id of the account. For a debt, give the amount that the user owes, without a minus sign.
If the balance looks strange, for example 10 times larger than the last one, Sidon saves nothing and gives you a question. Ask the user. Add `--sure` to the
command only when the user says that the balance is right.

## 4. Categories

Sidon gives each line a category: first with the rules of the user, then with general words such as "pharmacy" or "supermarket",
and then with the category that the bank prints in a CSV file.

1. Run `./sidon refresh`, then `./sidon review`. `not_clear` has the shops without a category, with the largest sums first. `guessed` has the
   categories that Sidon chose with a general word. Each row is 1 shop, also if the statements print another store number each time:
   - `text` is what all its lines have in common. Use it as the rule. `texts` shows some of the full texts. If they are different shops, for example
     after the name of a payment service, use longer texts.
   - `suggest` is what the user said before about the same shop. `because_of` is the earlier line. Use it without a question.
   - `also_fits` shows other shops that the rule would change too. Then use a longer text, or give each of them its own rule.
   - `same_start` shows a start that many of these shops share, such as `DEMODASH *` for a delivery service. If it always means the same category, 1 rule with
     this start is enough for all of them, also for the next ones. If it is a payment service for every kind of shop, do not use it.
2. Save every text that is clear to you, all at once, without a question:
   `./sidon rule '{"Example Foods": "Groceries", "Demo Noodle Bar": "Eating out"}'`. Correct a wrong guess in the same way.
3. Ask the user only about the rest, in 1 short list: "What is Sample Studio, 84.00 on 12 June?" The user answers all of them in one message.
   A row with `ask` is a new sender of money. Read this question to the user 1 time for each sender, and never answer it yourself:
   - Income, such as a salary or a fee for work: `./sidon rule "Kim Example" Income`.
   - A gift or support: `./sidon rule "Kim Example" "Gift or support"`. It is income in its month, and the forecast does not expect it again.
   - The sender pays you back: ask for what, and save this category: `./sidon rule "Kim Example" "Eating out"`. The money then lowers the spending of this category.
   - A sender can give a gift 1 time and pay back another time. Then use `--line` with the id of the line.
4. Run `./sidon refresh` and `./sidon review` again until `not_clear` is empty or the user says that it is enough.
5. Say in 1 sentence what you chose: "I sorted 41 new lines. The page shows the categories. Tell me if one is wrong."

- A rule fits every line with this text, in the past and in the future. Use the part of the text that stays the same each month. The longest rule wins.
- For one line only, and not for every line with this text: `./sidon review --lines` shows the ids. Then run `./sidon rule --line 0123456789abcdef Travel`.
- The dashboard shows 1 name for each shop, and the text of the bank below it. If a name is not good, or if 2 names are the same shop, choose the name:
  `./sidon name "EXMPL FDS" "Example Foods"`. The first text is a part of what the bank prints. This changes no number and no category. `./sidon name` lists
  the names, and `--off` takes one away.
- 1 line can be 2 things, such as food and a gift in the same shop, or a dinner that a friend pays back in part. `./sidon split "Example Foods"` shows the lines
  with this text and their ids. Then divide 1 line: `./sidon split 0123456789abcdef '{"Groceries": "60.00", "Family": "rest"}'`. With a note, use a list:
  `./sidon split 0123456789abcdef '[{"category": "Groceries", "amount": "60.00"}, {"category": "Family", "amount": "rest", "note": "Gift"}]'`. A part can also
  go to an own account: `"account": "savings"`. `./sidon split 0123456789abcdef --off` makes it 1 line again.
- `./sidon category` lists the categories. If the user wants a new one: `./sidon category add Pets`.
- `Income` is money that the user receives and can expect again. `Gift or support` is money that the user receives and cannot expect again. `Transfer` is a move between own accounts or a payment of an own debt. It is not spending.
  `Value change` is for investments. Money that the user puts in an investment is a `Transfer`.
- "other side not seen" means that Sidon saw only one half of a transfer. Often the other statement is missing. If no statement is missing, ask the user:
  "Where did the 500.00 from 10 June go?"
  - To an account in Sidon that shows only its value, such as a fund, a loan or cash: `./sidon rule "Sample Brokers" --account demo-fund`. The text is from the
    line of the bank. For 1 line only: `./sidon rule --line 0123456789abcdef --account demo-fund`. Then the money is new money in the fund, and not growth.
  - To pay for something: save a rule with the category.
  - To an account that is not in Sidon: ask if the user wants to add it.
- "only the other side looks like a transfer" means that 2 accounts show the same amount, but only 1 of the 2 texts says that it is a transfer. Sidon counts it
  as one. Ask the user: "Did 100.00 go from Everyday to Savings on 4 June?" If not, save a rule with the correct category for that line.
- The money of a new loan is a `Transfer`, not income. Sidon joins it with the loan if the loan is an account in Sidon. If the user took a loan and has no
  account for it, add the loan first (skill `setup`).
- A loan payment can have 2 lines. The first line lowers the debt and is a `Transfer`. The second line ends with "interest, escrow and fees" and is spending.
  Sidon makes them when the bank shows the payment, and the loan shows how much the debt fell: on its statement, or between 2 balances that the user typed.
  - If a payment of a loan says "other side not seen", ask the user for the balance of the loan on a day after the payment. If the text of the bank does not
    name the loan, also save its usual payment: `./sidon account home-loan payment 1180.00`.
  - For a cost that belongs in another category: `./sidon rule "interest, escrow and fees" Housing`.

## 5. Close the month

Run `./sidon close 2031-06`. A month closes only when Sidon knows the state of each account. If the answer has `"closed": false`, nothing is wrong. Read
each question in `ask` to the user. Never answer one yourself, and never guess an answer. Give all answers in 1 command:

```
./sidon close 2031-06 --accounts '{"juniper-card": "later", "old-card": "closed 2031-06-17", "new": "no"}'
```

| The user says | What you do |
|---|---|
| "I forgot it" | Take the file. Run `sort` and `read` again, and then `close` |
| "It comes later" | `"later"`. The month closes and says that it is not complete. Sidon asks again in the next month |
| "The bank sends no statement for this time", for example for a card without a purchase | `"none"` |
| "I closed the account" | `"closed 2031-06-17"`, with its last day. Ask for its last statement too, because the balance must end at 0 |
| "The value did not change", for an account without statements | `"same"`. For a new value, run `./sidon balance` first |
| "I have a new account" | Add it with the skill `setup`, "Add an account later". Then `"new": "no"`. When there is no new account, also `"new": "no"` |

Then read the rest of the answer:

- `systems`: `tracker`, `books` and `comparison` must say `done`. If one says `failed`, use the skill `reconcile`. The month is not closed.
- `accounts` shows the state of each account in this month. The dashboard shows the same list in the tab Analysis.
- `not_complete`: the statements of these accounts stop before the month ends. Say which lines are still missing. The user can wait, or accept the
  month for now. When the next statement is there, run the same `close` again. It is always possible to close a month again.
- `differences`: `TIMING` is normal and needs one sentence. `MISSING DATA` needs a file. `ERROR` needs the skill `reconcile`.
- `details` is there only if the newest statement prints another limit, rate or payment than the user typed. Read it to the user. If the statement is
  right, run the command that it shows.
  `details` also has a question when the user typed an interest rate that does not fit the interest on the statements. The text has a command for each answer.
- `next_month` is there after a close, if the user did not name the large costs of the next month yet. Ask the question in `ask` 1 time. Save the answer with the
  command in `how`: `./sidon plan 2031-07 '{"Dentist": "500.00"}'`, or `none`. If the user says nothing, save nothing. Then run `./sidon refresh`. The forecast
  leaves out the large purchases of the past and adds the named costs. An answer counts until day 15 of its month, and the first forecast stays too.
- `closed_months` is there if a month that the user closed before is not the same now. A text with "Expected" is about lines that were still missing at that
  close, such as the rest of a card period. For another text, tell the user what changed and ask if it is right. When it is right, add `--changed` to the
  close: `./sidon close 2031-06 --changed`. If it is not right, find the statement, the rule or the balance that changed it.
- `open` must be empty. Do not call a month finished while a difference is open.

Keep each decision of this close: `./sidon decision "The words of the user" "What you did"`.

If `facts` in `./sidon analysis 2031-06` says that money left and no other account shows it, ask the user where it went. A payment gets a category
with `./sidon rule`. For an account of the user that Sidon does not know yet, use the skill `setup`.

If a fact says that something looks like a regular bill, ask the user if it is one. When it is, add it to the list: `./sidon setup again bills`, and give
the complete list with the new bill. If a fact says that a bill did not come, ask the user before you say more. The bill can be paid from another account.

## 6. Notes for the month

The tab **Analysis** has 2 parts: what Sidon finds by itself, and your notes. Write the notes after the month is closed.

1. Run `./sidon analysis 2031-06`. It prints the numbers of the month, what Sidon finds by itself (`facts`), and the notes of the month before.
2. Write 2 to 4 notes, at most 6. Do not repeat a fact that Sidon shows already. Explain it, connect 2 facts, or give the user 1 clear next step.
3. Save them. This also puts them on the dashboard:
   ```
   ./sidon analysis 2031-06 --notes '[{"kind": "good", "title": "Your card is almost paid", "text": "The next payment can end it."}]'
   ```

| `kind` | For |
|---|---|
| `watch` | A cost or a risk that the user must look at |
| `good` | Something that went well |
| `idea` | 1 thing that the user can do next month, small and clear |
| `report` | What became of an `idea` of the month before. It needs `state`: `done`, `better`, `mixed` or `worse` |

- Write a `report` for each `idea` of the month before. In this way, the notes follow 1 plan from month to month.
- Use only amounts and percentages that `./sidon analysis` prints, in the same form. Sidon refuses a number that it did not calculate.
- A title has at most 80 characters, a text at most 400. Write as you speak with the user: short and plain.
- Never write which investment to buy or sell, and give no tax or legal advice. An idea about spending, fees, interest or a reserve is fine.
- Sidon hides a note when its numbers change, for example after a late statement. Then write it again.

## 7. Explain the result

`./sidon analysis 2031-06` has every number that you need. Use at most 7 short sentences:

1. What came in, what went out, and what was kept.
2. The 2 or 3 categories that changed most.
3. The net worth and its change. `why_net_worth_changed` has the parts of the change. Name the largest one that is not `kept`.
   If there are investments: what the user put in, and the growth.
4. The forecast. `forecast_of_this_month` says if the spending was inside the range. `forecast_for_next_month` has the amount, the range and the bills
   that must come. Say the range, not only the amount. If the forecast is not there, Sidon needs 4 complete months, or a statement is missing.
5. What is missing or not certain.

If December is closed, or the user asks about a year, run `./sidon analysis 2031`. It has the sums of the year, the same months of the year before, what the user paid for each debt and bill, the
largest purchases and the facts of the year. On the dashboard, the switch **Month** and **Year** opens it.

Open `my/dashboard.html` for the user on a computer. The spreadsheet is `my/workbook.xlsx`.

## 8. Finish

If `./sidon status` has `suggest`, ask its question now, 1 time, and do what `how` says. It is about an icon for Sidon on the phone and the computer.

Do the steps in "End of every work step" in `AGENTS.md`: refresh, publish if the user has a page, save, and commit and push if there is a repository. In a
cloud session, tell the user about the merge.
