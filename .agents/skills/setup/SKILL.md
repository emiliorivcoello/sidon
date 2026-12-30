---
name: setup
description: Lead the user through the first setup of Sidon, one question at a time, and continue a setup that stopped. Use it when `./sidon status` shows that the setup is not done, when the user says "set up Sidon", "start" or "continue", and later to add an account, correct an answer, create or change the passcode, or move to a new computer.
---

# Set up Sidon

`./sidon setup` prints the next question. `./sidon setup answer VALUE` saves the answer and prints the question after it.
Sidon saves each answer at once. The user can stop at any time. To continue later, run `./sidon setup` again.

## Before the first question

1. Say this in your own words: "I ask some questions about what you own and what you owe. Then you drop all your statements in 1 place. I sort
   them, read them and build your dashboard. You can stop at any time, and you can say skip to each detail." The setup has 8 steps. Say the name of the
   step when a new step starts.
2. Look at `place` and `repository` in the status. `the user's own copy` must be private (the rule is in `AGENTS.md`). If the repository is a fork of a
   public one, GitHub cannot make it private. Then the user makes a new private copy from the template (`INSTALL.md`). With `none`, there is
   nothing to check: the data stays on this computer.
3. **In a cloud session, do the passcode first**, before any other question. Without it, Sidon cannot save anything, and the user
   needs a new session after it. See "Passcode in a cloud session".

## The loop

Run `./sidon setup`. Then repeat:

1. Read `ask` and `answer_form`. Ask the question in plain words. Ask one question, then wait.
2. Change the answer to the form in `answer_form`. Run `./sidon setup answer VALUE`.
3. Say in a few words what you saved. Go to the next question.

**Do not ask again for what the user already said.** The first answer often covers many of the next questions. Put everything that the user said about an
account in 1 answer. `number` shows where you are, such as "2 of 5 about Juniper card". `next` shows which details follow.

**After the first 2 kinds of accounts, make it shorter.** For the kinds that the user did not name, ask one question for all: "Do you also have
retirement accounts, crypto, or anything else of value?" Later: "Do you owe anything else, such as a car loan, a student loan or money to a
person?" Then answer each question of Sidon, with `[]` for "none".

**The details of an account** (`about:`) make the spreadsheet and the dashboard better. Before the statements, Sidon asks only for the type and the bank. The name of
the bank is the most useful detail, because Sidon sorts the statements with it. The rest waits for the statements: they print the balance, and often the limit, the
interest rate, the payment, the payment day, the end and the last digits of the number. Sidon takes these itself. After step 6, it asks only for what no statement
prints. The user can say "I do not know": answer `skip`. For the rest of this account: `skip all`. The user can add each detail later.
If the user tells a detail before Sidon asks for it, save it at once. What the user says counts more than the statement.

Examples of the form, in the order of the questions:

| Question | What it is | Example |
|---|---|---|
| `track` | Step 1. The accounts, in the words of the user | `./sidon setup answer "My bank, 1 card, my home and the loan for it"` |
| `currency` | One currency for all | `./sidon setup answer USD` |
| `bank` | Step 2. What the user owns | `./sidon setup answer '[{"name": "Everyday account", "type": "checking"}]'` |
| `about:everyday-account:institution` | 1 detail | `./sidon setup answer "Example Harbor Bank"` |
| `investment` | | `./sidon setup answer '[{"name": "Investments", "institution": "Sample Meadow Invest", "balance": "18200.00"}]'` |
| `retirement` | | `./sidon setup answer '[]'` |
| `property` | No statements, so the user tells the value. If it is from another day, add `"date": "2031-01-31"` | `./sidon setup answer '[{"name": "Home", "source": "manual", "type": "home", "balance": "265000.00"}]'` |
| `crypto` | | `./sidon setup answer '[]'` |
| `other-asset` | | `./sidon setup answer '[]'` |
| `card` | Step 3. What the user owes | `./sidon setup answer '[{"name": "Juniper card"}]'` |
| `about:juniper-card:institution` | Several details in 1 answer, if the user knows them | `./sidon setup answer '{"institution": "Sample Juniper", "limit": "3000.00", "number": "4417"}'` |
| `loan` | | `./sidon setup answer '[]'` |
| `mortgage` | | `./sidon setup answer '[{"name": "Home loan"}]'` |
| `about:home-loan:institution` | The user does not want to give details now | `./sidon setup answer "skip all"` |
| `other-debt` | | `./sidon setup answer '[]'` |
| `time_zone` | Step 4. Find the name from the city | `./sidon setup answer America/Denver` |
| `income` | Regular income after tax | `./sidon setup answer '[{"name": "Salary", "amount": "4200.00", "every": "month"}]'` |
| `bills` | Regular bills | `./sidon setup answer '[{"name": "Internet", "amount": "45.00", "every": "month", "day": 10, "match": "Demo Fiber"}]'` |

- `source`: `statements` means that the user has PDF or CSV files. `manual` means that the user tells you the value from time to time.
- Give each account a short name that the user knows. **Never ask for an account number.** Sidon refuses it. If the user has 2 cards at 1 bank and tells you the
  last 4 digits, add them as `"number": "4417"`. Then Sidon knows which file belongs to which card.
- `every`: `week`, `two weeks`, `half month`, `month`, `quarter` or `year`.
- `match` is a part of the text that the statement shows for the bill. If the user does not know it, leave it out and correct it later.
- For a debt, the amount is what the user owes, without a minus sign.
- For a `manual` account, use the oldest date that the user wants to see. The net worth starts in the first month in which every account has a balance.
- If a name has an apostrophe, write the JSON in `my/answer.json`. Then run `./sidon setup answer "$(cat my/answer.json)"`.

In a cloud session, save (the steps are in `AGENTS.md`) after step 4, after the statements, and at the end.

## Step 5: all statements in 1 place

Say: "Drop all your statements in 1 place now. The order, the folders and the file names do not matter. I find out which account each file belongs to."

- The best file is the monthly statement as a PDF, because it prints a balance at the start and at the end. A CSV file is good if it has a balance on
  each line. The more months, the better. 3 months are a good start.
- **On a computer:** open the folder for the user, with `open my/inbox` on a Mac or `explorer my\inbox` on Windows. Say: "Put the files in this folder.
  Write here when you are done."
- **In a cloud session:** the user attaches the files in the chat. Copy them from the place of the upload to `my/inbox`. Never copy them to another
  folder of the repository.

If the user has no statement for an account now: `./sidon setup answer '{"skip": ["home-loan"]}'`.

## Step 6: sort and read

Run `./sidon sort`. Sidon looks into each file, finds the account and the dates, and builds a reader for each new layout that it can prove to the cent.
Then work through the groups. `next` says what to do:

| `next` | What to do |
|---|---|
| `read` | Nothing. The reader is ready |
| `ask` | Ask the user which account this is. Use `say`: the likely accounts come first. Tell the user the dates and `shows`, such as the last digits of the number and the limit. Then run `./sidon sort --account ID FILE FILE` |
| `new` | The user has an account that is not in the list. Ask what it is. Add it with `./sidon setup add KIND LIST`. Then run `./sidon sort` again |
| `build` | Sidon knows the account, but not the layout. Look at `first_rows` first: do they show the bank of this account? Then build the reader with the skill `statement-reader`. The user does nothing here |
| `problem` | Read `say`. A scan or a file with a password has steps in the skill `statement-reader` |

**Show the user the result before you read anything.** Use 1 short table: the account, the number of files, the first and the last day. Ask: "Is this right?"
Then run `./sidon read`. Each file must have the status `added` or `known`. For a `problem`, use the skill `statement-reader`.

- A CSV file does not say which days it covers. Ask for the dates of the download, and read this file alone and first:
  `./sidon read my/inbox/FILE --period 2031-06-01 2031-06-30`. If it has no column with the balance, ask which balance the bank showed at the time of
  the download too, and add `--balance 1234.56 2031-06-30`.
- To leave a file out: `./sidon setup answer '{"leave_out": ["old.pdf"]}'`.
- A file went to the wrong account: `./sidon statements` shows the ids. `./sidon statements --take-back ID` puts the file in the inbox again.

Say the result in plain words: "I can read all your statements. Every line adds up to the printed balances, to the cent."

## Step 7: what is missing

First, Sidon asks for the details that no statement prints (`about:`). Use the same loop as before.

Read the list to the user in plain words. Say what each gap means: "Without the March statement, the spending of March is too low."
The user can add files now, or continue: `./sidon setup answer continue`. The dashboard shows what is missing. It never guesses.

## Step 8: passcode, starting balances, dashboard

### Passcode on a computer

1. Say: "A window opens now. Type a new passcode with 10 digits. Do not write it here in the chat. Do not use a birthday or a pattern."
2. Run `./sidon passcode window`. It asks 2 times. Then a second window shows the setup code, and the code is in the clipboard.
3. Say: "Save the passcode and the setup code in your password manager now. Each new phone or computer needs both. Nobody can bring them back."
   To see the window again: `./sidon passcode code`.
4. If no window can open, the user opens a terminal in the folder of Sidon and types `./sidon passcode set`.

### Passcode in a cloud session

Do this before the first question, because the values reach only a new session.

1. If `./sidon passcode` prints `ready`, stop here. The passcode exists.
2. Run `./sidon passcode cloud`. It prints 2 lines with a new setup code. Give the user the 2 lines one time.
   If this copy has a setup code already, the command does not print it. It says where the user finds it.
3. Say: "Save the setup code in your password manager. Choose a passcode with 10 digits, without a pattern, and save it there too.
   Do not write the passcode here."
4. Tell the user where the 2 lines go: "Open the settings of the cloud environment that this session uses. Find the **environment variables**. Paste the 2 lines.
   Replace `your-10-digits` with your passcode. Save the settings." Say where these settings are in your own service, with the names of the buttons. If you do not know
   it, look in the help pages of your service. The values must be environment variables that the session itself can read. In some services, a **secret** reaches only the
   start of the environment.
5. Say: "Anyone who can use this environment can read these values. Use an environment that only you can use."
6. Say: "Now start a new session with the same repository and the same environment. Write there: Continue the setup of Sidon."

If this session already holds answers or files, they are lost in a new session. Then replace step 6: ask the user to save the 2 values, to keep
this session open, and to write again after about 15 minutes. In some services, a paused session reads the new values when it wakes up. Run `./sidon passcode`.
If it prints `ready`, save, commit and push. If not, wait again, or start again in a new session.

### Starting balances

Show the list: the name, the amount in `shown`, the date, and "you owe" for a debt. Ask: "Are these amounts correct?"
`details` shows what Sidon found on the statements, such as the limit and the interest rate. Show it too, and correct a wrong value with
`./sidon account juniper-card limit 3000.00`. Compare the balances with the statements yourself first. Read each `note` and explain it: the user told another amount than the statement shows, or an account has only a new value, so the net worth starts late.

- To correct one: `./sidon setup answer '{"home-loan": {"amount": "184000.00", "date": "2030-12-31"}}'`. Change it only when the user or a
  statement shows the correct amount.
- When the user agrees: `./sidon setup answer approve`.

### First dashboard

1. Run `./sidon refresh`. `tracker`, `books` and `comparison` must all say `done`.
2. Look at the categories before you show the page. Sidon chooses many of them itself. Follow "Categories" in the skill `monthly-update` for the rest.
3. Look at the differences. `TIMING` is normal. For `ERROR`, use the skill `reconcile`.
4. Run `./sidon close YYYY-MM` for the newest complete month. It asks about the state of each account first. Follow "Close the month" in the skill `monthly-update`. From then on, Sidon warns when a later month is not closed.
5. Write the first notes for the tab **Analysis**. Follow "Notes for the month" in the skill `monthly-update`.
6. Show the result:
   - On a computer, open `my/dashboard.html` in the browser.
   - In a cloud session, tell the user the main numbers in the chat. To show the page, run `./sidon publish --to /tmp/sidon-page` and
     send the file `/tmp/sidon-page/index.html`. It opens on a computer, with the setup code and the passcode.
7. Explain it in 4 sentences: what came in, what went out, what the user owns minus what the user owes, and what is missing. Show the eye button:
   it hides every amount when somebody looks at the screen.
8. Save, commit and push, as `AGENTS.md` says for this place.

### The phone and the computer

Sidon is much better to use as an app: 1 tap on an icon opens it. So recommend it, and let the user decide. The end of the setup and `./sidon status` have `suggest`
with the question in `ask`. If you can show a picture, show `guide/images/poster.png` first: it has the page on a computer and on 2 phones, with fake data.

| The user says | What you do |
|---|---|
| Yes | `./sidon setup app yes`. Go on with the skill `publish`. It leads the user through each step: the web page, the icon on each phone and computer, and Face ID or the fingerprint |
| Later | `./sidon setup app later`. Sidon suggests it 1 more time, after the next closed month |
| No | `./sidon setup app no`. Do not ask again. Say that it is always possible later |

At the end, say what comes next: "Next month, open the folder Sidon in your AI assistant and say: Run the monthly update."

## Add an account later

`./sidon setup add card '[{"name": "Second card"}]'`. The kinds are `bank`, `investment`, `retirement`, `property`, `crypto`, `other-asset`,
`card`, `loan`, `mortgage` and `other-debt`. Then run the same loop: `./sidon setup` asks for the details, the statements and the starting balance.

## Correct an earlier answer

`./sidon account` shows every account with its details and its id. Correct 1 thing at a time. Then run `./sidon refresh`.

| What changes | Command |
|---|---|
| Name | `./sidon account juniper-card name "Travel card"` |
| Interest rate, `limit`, `payment`, `due_day`, `ends`, `institution`, `type` | `./sidon account juniper-card rate 19.9` |
| The statement is right, and the typed value is old | `./sidon account juniper-card limit statement` |
| The user closed the account. Its history stays | `./sidon account juniper-card closed 2031-05-31` |
| The account was not open before its first balance. Then it counts as 0 in the months before. A loan that starts at 0 needs no answer | `./sidon account juniper-card new yes` |
| The account is in Sidon by mistake and has no statements | `./sidon account juniper-card remove` |
| The account has no statements any more | `./sidon account juniper-card source manual` |
| Wrong starting balance, or older statements came | `./sidon account juniper-card start again`. Then `./sidon setup` shows the new balance to approve |
| Income, bills, time zone or currency | `./sidon setup again bills`. Give the full new list. `saved_before` shows the old one |

The currency can change only before the first amount, because Sidon does not convert amounts.

## Change the passcode

- **On a computer:** `./sidon passcode window`. The setup code stays the same. If somebody else knows the setup code, add `--new-code`. Then each device needs
  the new code.
- **In a cloud session:** in the environment variables, the user adds a line `SIDON_OLD_PASSCODE=` with the old passcode and puts the new one
  in `SIDON_PASSCODE`. Then the user starts a new session. There, run `./sidon passcode change` before `./sidon open`. After the push and
  the merge, the user removes the old line.

Then run `./sidon save`, and `./sidon publish` if there is a page. Save as `AGENTS.md` says. Tell the user: "Old copies in the history of GitHub still
open with the old passcode and the setup code." On a phone with Face ID, the user types the new passcode 1 time. The other computers of the user need the
step below.

## New computer

- **On a computer:** the user gets a copy of the private repository there. `INSTALL.md` has the steps. `./sidon passcode window --restore` asks for the passcode and
  the setup code. Then run `./sidon open`.
- **From a computer to cloud sessions:** the user puts the passcode and the setup code that already exist in the environment variables, as
  `SIDON_PASSCODE=` and `SIDON_SETUP_CODE=`. Follow steps 4 to 6 of "Passcode in a cloud session". Never make a new setup code for saved data.
- **From "only on this computer" to a private copy on GitHub:** do "Get the GitHub program" and the last part of "Check that it is private" in `INSTALL.md`, so that git
  has a name. If the folder has no `.git`, run `git init -b main`, `git add -A` and `git commit -m "Sidon"` first. Then run
  `gh repo create my-sidon --private --source=. --remote=origin --push`. Check that it is private. After that, save, commit and push.
