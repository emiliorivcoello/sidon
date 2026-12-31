# What changed in Sidon

The newest version is first. Each version says if Sidon calculates any number in a new way.

## 0.4.0

The first screen answers in seconds, and a new tab shows your cash flow. You repair fewer numbers: Sidon knows a bill whose tip came later, and it separates
your salary from gifts. The forecast knows the large costs that you expect.

### New

- The Overview answers first. It has 4 short cards: your net worth with its parts, this month, what needs your attention, and what is ahead. Press a card, and
  the tab with the details opens. Before, the first page had up to 8 long cards.
- The new tab Cash flow has your income, your spending, the forecast and what changed most. "What changed most" now compares with the month before and with
  your usual month.
- "Needs attention" shows the 3 most important points. An open difference between the 2 systems and missing data always come first.
- The tab Net worth has a new card, "Your way to zero". It shows the month of the last payment of each loan, what you still owe, and the interest until then.
  Sidon needs the interest rate and the payment of the loan for it.
- The tab Spending has a switch: "All spending" and "Regular bills".
- On a phone, "All advice" on the Overview opens the Analysis. On a computer, the Analysis stays in the menu.
- The year has the same form: short cards on the Overview, and the charts in Cash flow.
- A bill counts 1 time when its tip comes later. If a newer CSV file shows the final amount, Sidon uses it. If the files cannot prove it, Sidon asks: "Is this 1 bill
  with a tip, or 2 bills?" The new command is `sidon bill`.
- The first 6 days of a CSV file without a balance are not complete, because a bank can put a purchase in the file before. Both systems now add what is missing there.
- Money from a person has 3 answers now: income, a gift or support, or the person pays you back. A gift is income in its month and has its own line. The forecast
  does not expect it again. Sidon asks 1 time for each new sender.
- After a close, Sidon asks which large costs you expect in the next month. With an answer, the forecast leaves out the large purchases of the past and adds the
  costs that you named. Without an answer, it works as before. The first forecast stays too. The new command is `sidon plan`.
- Sidon calculates the interest rate of a loan from its statements. The dashboard says if a rate is printed, calculated or typed. If the rate that you typed does
  not fit, Sidon asks. "Your way to zero" also shows what a larger payment changes.
- `sidon publish` stops if an error is open, if a system failed, or if the page is older than your data. You can say "publish it anyway", and the page shows the
  error.
- The file `decisions.md` in your folder keeps what you decided, with the date. Your assistant reads it before it asks. The new command is `sidon decision`.

### Better

- The interest on the statement of a loan no longer shows as "looks like a regular bill".
- Large amounts have no cents, so they are easier to read. The cents are still in single purchases and bills, in the check of the 2 systems and in the workbook.
- The locked page runs only the scripts from the files of Sidon.
- If another version of Sidon made your dashboard, `sidon publish` asks for a refresh first.
- `sidon passcode cloud` prints a new setup code only. If this copy has a code already, it says where you find it.
- The scan for personal data checks the complete name of a GitHub address that hides an e-mail.

**Numbers:** Spending can change if you use CSV files without a balance: a bill with a late tip counts with its final amount, and a purchase that only 1 of 2 files shows counts now. The forecast changes only if you name a gift or your large costs. A loan without a typed rate can show a rate now. The dashboard rounds large amounts to whole ones, and only on the screen. The interest until the last payment is a new estimate.

## 0.3.0

You can look at a whole year, and Sidon says what the next month will probably cost. It checks each month if a statement is missing. It works
with every AI assistant. Tests with months that were closed before found most of the repairs below.

### New

- You can look at a whole year. Income, spending and what you kept are added up from the first month, as sums and as lines that go from month to month. The
  same is true for your regular bills, and for each debt: what you paid, how much of it was interest, escrow and fees, and how much the debt went down.
  There is also an average month, each category with its shops, the largest purchases, and why your net worth changed. Sidon compares the year with the
  same months of the year before, if it has them. The workbook has a new tab, Years. Your assistant can read a year too.
- A switch goes from **Month** to **Year**, on the phone and on the computer. Then the buttons, the arrows, the arrow keys and a finger that moves to the
  side go from month to month, or from year to year.
- Sidon says what the next month will probably cost: your regular bills, and the average of everything else. The range shows how wrong this can be. Sidon
  measures it on your own months: it does the same calculation for each month that is over, only with what it knew before. A bill that comes 1 time
  a year is in the right month. When you close a month, Sidon saves the forecast for the next one, and later the dashboard says if it was right.
- If your months are very different from each other, the forecast says that it is only a rough guess.
- Sidon finds the bills that you did not name, also if the amount changes each month, as for electricity. It looks at the days between 2 payments. So a
  bill on 1 May and 31 May is right, and a cafe that you visit each month is not a bill. It says when a bill costs more, and when one did not come.
- Sidon checks each month if the statement of each account is there. It learns how often each account gets one, so a card is late after 1 month, and a retirement
  plan with 1 statement each quarter is not. If one is not there, Sidon asks: did you forget it, does it come later, or is the account closed? It also asks if you
  opened a new account. A month closes only when each question has an answer. The tab Analysis shows the list for each month.
- The list of your accounts says "Not due yet" for a plan with 1 statement each quarter, until that statement must be there.
- If the balance is the same before and after a forgotten statement, Sidon finds the hole now. It also says when a value that you type is old, when a closed account
  still has a balance, and when a closed account has a new statement.
- You can divide 1 line into parts, such as 60.00 for food and the rest for a gift. Each part has its own category, and both systems count each part.
  Say to your assistant: "Divide the 100.00 of Example Foods on 5 June".
- Sidon remembers what a month looked like when you closed it. If a late statement, a new rule or a corrected balance changes it, the dashboard
  says which month changed, by how much, and which lines are new. The message stays until you close the month again.
- Sidon recommends to open it like an app, with an icon in the Dock and on the home screen of your phone. It suggests this at the end of the setup and at the end of the
  dashboard on your computer. It is your choice. After a "no", Sidon does not ask again. After "later", it asks 1 more time.
- Sidon works with every AI assistant that can open a folder and run commands. No text, screen or instruction prefers 1 company. The instructions are in the
  open form that many assistants read: `AGENTS.md` and the folder `.agents/skills`. They replace the files that only 1 assistant could read. The guide has a
  list of assistants with the places to press. Does your assistant not know Sidon after the update? Say: "Read AGENTS.md first".
- For a session on a temporary computer, `SIDON_PLACE=cloud` tells Sidon the place, in every service.
- Sidon has 1 written design now, in `DESIGN.md`. The dashboard, the lock screen, the guide and the workbook take every color, size of text, corner and space from
  1 file. Before, there were 4 lists. There are 9 sizes of text and not more than 20. The titles in the workbook have the purple of Sidon.

### The numbers are more exact

- The net worth counts each payment and each purchase at once. Before, it used the last balance that a statement prints, also when Sidon knew the lines after it.
  So a loan that you paid back on 28 March still counted until its next statement. Now both systems give the same balance for the end of each month.
- The money of a new loan is not income. Sidon joins the deposit with the loan, also when the first statement of the loan opens with the
  whole debt. If a new loan pays back an old loan or a card, that is not spending. Only the part that the lender keeps is a cost.
- If you have 2 loans at 1 lender, Sidon looks which loan shows the payment on its statement. So the interest counts, also for an extra payment and also when the
  bank prints only the name of the lender. A payment before a new loan started belongs to the old loan.
- A new loan no longer hides the net worth of the months before it: it counts as 0 there. If another account hides a month, the page says which one. If that
  account was not open yet, tell your assistant.
- If a loan statement prints a payment with its parts, such as principal 600.00, interest 1,100.00 and total 1,700.00, Sidon takes the whole payment. Before, it
  could take the first part and say that the payment is too small. If the debt goes down each month, Sidon does not say this any more.
- If 2 of your accounts at 1 bank have the same last 4 digits, Sidon keeps them apart. It then keeps as many more digits as it takes to tell the 2 accounts apart.
  Before, the second loan at 1 lender could go into the first one, without a warning.
- For an investment or a retirement plan, Sidon finds the money that went in or out, also if the statement prints only a sum such as "Contributions 500.00". New
  money is not growth. If the summary of a statement does not agree with the reader, Sidon refuses the statement. If it is not clear, Sidon shows no growth and says
  why. Before, such deposits counted as growth.
- If a statement of an investment covers 3 months and lists each deposit, each month gets its own deposits. Before, all of them were in the last month, so the net
  worth of the first months was too low. Sidon also reads the table of a broker with 1 column for money in and 1 for money out: a deposit that came back is no new
  money. The cash at the start and at the end proves the table.
- If the statement of an investment covers 3 months, the page says that it prints no value for the months between.
- A purchase on a card is spending, also when its text says "auto pay". A bill such as "Example Electric autopay" is spending too. Before, Sidon called them transfers.
- A payment to your own card is not spending, also when no statement shows the other side and the bank writes the name as 1 word, such as "Examplecard Payment".
  The same is true for money that goes to a fund with the name in the text. "Card payment to Example Foods" is a purchase with a debit card, so it is spending.
- The last payment to a card with the last digits in its text is no spending, also if you have more accounts at the same bank and no statement shows the other side.
- If the text of a transfer prints the last digits of your other account, such as "Transfer to Sav ...4321", Sidon joins it only with that account. Money to savings
  never pays a card. Before, 2 equal amounts on 1 day could change places, and then a card payment counted as spending.
- If 2 payments with the same amount leave on 1 day, the name in the text decides which one arrived in your fund. Amounts below 1.00 can be equal by chance,
  so Sidon joins them only with a name.
- A closed card that you paid no longer counts as debt. Its last payment comes after its last statement, so Sidon now takes it from your bank account. If no account
  shows the payment, you can say that nothing is left on the card.
- Many statements print a summary: the total of the payments, the purchases, the fees and the interest. Sidon compares it with the lines. So it finds a
  purchase and its refund that are both missing. Before, the balances agreed and nobody saw it.
- When you type a balance, Sidon compares it with the last one. If it has an extra digit or a wrong minus sign, or if it belongs to another account,
  your assistant asks you first and saves nothing.
- A CSV can miss a purchase that the bank wrote down after your download. If a PDF of the same days has it, both systems count it now. A balance that a statement
  prints counts more than a balance that you typed.
- A deposit that the bank sent back is no longer in "left, and no other account shows it", because the same account shows the money again. A loan that starts later
  does not count in the months that your bank accounts cover.

### Sidon reads and sorts more files alone

- Sidon reads many more statements without a new reader: a card with a bill for every year, a card with 2 balances, a store card, a loan with a table, a bank account
  and a savings account in 1 file, an investment account and a retirement plan. Each one must still agree to the cent, or Sidon does not accept it.
- Sidon reads more statements without help: a period without a year, a bill that prints only its own date, a loan row with principal, interest and the full
  payment, a row without a date, and hidden marks in the page. If a bank changes its layout and the words stay the same, Sidon makes a new reader for it.
- Sidon knows an account by the last 4 digits also when the statement prints the full number. The number of another account in a transfer does not count. If a bank
  statement shows another number than the account has, Sidon asks you.
- Sidon finds an account number also when it stands below its label, or has letters in front of it. A number in an address does not count. Your name and your address
  are no longer a mark of a layout, so a reader still works after you move.
- For a CSV file with the number of the card in a column, Sidon knows the account.
- For a CSV file, Sidon looks at the last digits in the name of the file, knows a short and a long form of the same bank, and proposes a card or a bank account
  before a loan. An old date in the text of a statement is no longer taken for its period.
- For a file without a balance, Sidon asks which balance the bank showed at the time of the download. A balance from another moment does not fit the lines.
- For a CSV of a card without a balance, Sidon looks at your payments to know which sign a purchase has. It asks you only if the file does not show it.
- Sidon refuses a statement if another one of the same account has the same days and other balances. Then 1 of the 2 files belongs to another account.
- Some bills print only their own date. If this date moves by some days, Sidon starts each bill on the day after the bill before it. Before, 2 bills could overlap,
  and Sidon said that they do not join.
- If you type the dates of a PDF, the monthly check still expects the next one a month later, and not at the end of the month.
- The setup refuses a type of account that does not exist, such as the name of a bank, and shows the types. The date of a new account counts now.

### Shops, categories and bills

- The dashboard shows 1 name for each shop, without the number of the store, the town or the code of a payment service. The purchases in the same shop are
  together, with their sum. Open the shop to see each line as the bank prints it. You can choose another name. The workbook has the names too.
- More purchases in the same shop are together: with and without the code of a phone payment, with a phone number, with a web address, or with another town.
- If the bank prints a new code after the same name each time, or prints the name 2 times, it is 1 shop. For a delivery service with many restaurants, your assistant
  sees that 1 rule can be enough for all of them.
- Words that your bank or card adds to many different shops are no longer part of the name of a shop.
- A PDF and a CSV can print the same purchase in 2 ways. Both systems now use the same text, so the purchase has 1 category.
- If a purchase is in a PDF and in a CSV of the same days, the category of the CSV counts for both, also if the 2 texts are different. "Internet purchase" says how
  you paid and not what for, so Sidon does not call it shopping. A credit is not a fee.
- Some CSV files print a category for each purchase. If the words of the shop say nothing, Sidon proposes the category of the bank, also for the same shop in your
  other accounts. Your own rules always win.
- Sidon proposes a category for more shops by itself, from general words such as "hotel", "dental" or "parking". So your assistant asks you less.
- Sidon knows more general words, such as "convenience", "salon", "laundry" and "lodging". A rented car is travel, and not housing.
- A bill is 1 bill, also if the bank prints its name in 2 ways. If 1 shop sends you 3 bills each month, your assistant sees all 3 in the year.
- 1 higher month does not end a regular bill: a phone bill of 80, 80, 88 and 80 stays in the list.
- A rent that leaves your account on 1 March, 31 March, 30 April and 1 June is 1 payment for each month from March to June. Before, the page showed 2 payments in
  March and none in May.
- A loan whose statement ends some days before the end of the month no longer stops the forecast. Its payment is on your bank account.
- An old card without new statements, or an account with a statement every 3 months, no longer stops the forecast. If the account is closed, tell your assistant.

### The dashboard, the workbook and the project

- A long message on the dashboard is now 1 line that opens, so the numbers stay near the top of the phone. The list of lines that Sidon is not sure about shows the 5
  largest first. The bars of a chart use the full height. If 2 regular bills have the same name, you see the day of each one.
- After an update that sorts shops better, Sidon says it 1 time for all closed months. A small loss of an investment shows "−0.3%" and not "0%", and has a red dot.
- Every text is easier to read, in light and in dark. Small red, green and gray text on a dark card was too faint. The first category and the eighth one are easier to
  see on a white card. A test measures the colors behind each text in a real browser, on a phone and on a computer.
- In the workbook, a payment for a loan without its own statement now shows the loan as the other account.
- Who uses AI for a proposal, an issue or a comment says where and how, and what a person checked. The rule is in `CONTRIBUTING.md`, and the forms ask for it.

**Numbers:** the income and the spending change in a month in which you took a new loan, or replaced a loan with another one. The net worth
changes in each month in which a statement ends before the last day of the month. The spending grows by the interest of payments that Sidon did not join
with a loan before, by bills with the words "auto pay", and by purchases with the words "card payment to". It falls by payments to your own cards and
funds that no statement of the other side shows. A closed card counts as 0 from the day of its last payment.
The growth of an investment changes if its statement prints how much money went in or out.

## 0.2.0

- The pictures on the front page and in the guide show the dark or the light design. Your device chooses, as in Sidon itself.
  A PDF cannot choose, so it shows the dark design.
- The tab Net worth says why your net worth changed since the month before: what you kept, the change in value of your
  investments, transfers that only 1 of your accounts shows, and lines that count in another month. The parts always add up to
  the change, to the last cent. A button on the Overview leads there.
- The Analysis tab warns you when money left and no other account shows it.
- The workbook has a new tab with the same parts for each month.
- Both systems calculate the new parts in their own way, and Sidon compares them.
- Sidon says when a statement is older than the starting balance. Its lines do not count, and before, nothing told you that.
- If you typed the value of an account and its statements came later, the statements count for their time. Before, the old typed value
  gave an error that stayed.
- A purchase or a salary is no longer half of a transfer, only because another account shows the same amount in the same week.
  If only 1 of the 2 texts says that it is a transfer, Sidon asks you.
- Sidon finds a slow transfer. The 2 sides can be 10 days apart if the texts are clear, and not only 5 days.
- A refund from a shop to your bank account lowers your spending. Before, it was income.
- Sidon reads more statements without help: statements with a title for each kind of line and no plus or minus, a list of checks, interest without
  a date, a reward on each row, a loan without transactions, and a card that prints only the last day. A file still counts only if it is right to the cent.
- Sidon splits a loan payment. The part that lowers the debt is a transfer, and the interest, the escrow and the fees are spending. This works when
  the statement of the loan shows only the principal, and when you type the balance of the loan.
- You can tell your assistant where money went when only 1 account shows it, for example to a fund whose value you type. Then this money is new money in the
  fund and not growth. If the text of the transfer has the name of the fund, Sidon sees it without a question.
- The setup asks fewer questions. A PDF statement often prints the credit limit, the interest rate, the payment, the payment day, the end of a loan and the
  last digits of the number. Sidon takes them from the newest statement, shows them to you, and asks only for the rest. What you type counts more.
- If you have 2 cards at 1 bank, Sidon knows which file belongs to which card by the last digits of the number. If it must ask you, it says what the file prints.
- Sidon tells you when the newest statement prints another limit or interest rate than the one that you typed.
- Sidon asks you about each shop 1 time. Before, each store number was a new text, such as "Example Foods #1234" and "Example Foods #0871".
  It remembers what you said about a shop, and it warns when a rule also fits another shop.
- The workbook has 3 new tabs. "Transactions" has every transaction with a real date, and you can sort and filter it. "Ledger" says for each entry where the
  money came from and where it went. "Trial Balance" shows every account of the ledger in each month, with a total that is always 0.
- The Analysis tab shows how the ledger gets from your starting balances to your net worth.
- "Your bank accounts cover ... months" counts the interest of a loan 1 time. Before, it was in your spending and in the payment too.

**Numbers:** Income and spending can change for a purchase or a salary that looked like a transfer, for a transfer that needed 6 to 10 days, for
a refund to a bank account, and for a loan payment that is larger than the fall of the debt. The balance of an account with typed values and statements
comes from the statements for their time. The months that your bank accounts cover can change if you have a loan. For an
investment with a typed value, money that a transfer brings is no longer a change in value. The limit, the interest rate and the payment of a debt
now come from its statement if you did not type them, and so does each number that uses them, such as the interest of a month. No other number that Sidon showed
before changes. The parts of the change in net worth are new numbers.

## 0.1.0

This is the first version.

- Your AI assistant guides you through the setup, one question at a time.
- Sidon reads statements in PDF and CSV. It accepts a file only if the lines explain the closing balance.
- 2 independent systems calculate your numbers. Sidon compares them and explains each difference.
- You get a dashboard and a workbook. A demo with fake data shows both.
- You can publish the dashboard as a locked web page, with an icon on your phone and your computer.
  A 10-digit passcode and a setup code lock the page. Face ID can open it too.
- The page opens with the logo, and a small vibration answers each tap.
- Your data stays in your own folder. An update never changes it.
- Sidon is free software under the AGPL 3.0. Who shares a changed version must share its code too. The name and the logo are protected.
  The page has a link to the code.

**Numbers:** This is the first version, so no number changed.
