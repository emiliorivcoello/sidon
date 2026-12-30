<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="src/sidon/assets/logo-white.svg">
    <img src="src/sidon/assets/logo.svg" alt="Sidon" width="300">
  </picture>
</p>

<h3 align="center">All your money on 1 private page. Your AI assistant sets it up with you.</h3>

<p align="center">
  <b>Step-by-step guide:</b> <a href="guide/setup-guide.pdf">PDF</a> | <a href="guide/setup-guide.html">web page</a>
  &nbsp; &nbsp; <b>How Sidon works:</b> <a href="guide/how-sidon-works.pdf">PDF</a>
  &nbsp; &nbsp; <b><a href="demo/README.md">Open the demo</a></b>
</p>

<picture>
  <source media="(prefers-color-scheme: light)" srcset="guide/images/poster-light.png">
  <img src="guide/images/poster.png" alt="The Sidon dashboard on a computer and on 2 phones, with fake data">
</picture>

You drop your bank statements in 1 place. Sidon finds out which account each one belongs to, reads it, and checks it to the last cent. Then you see what
came in, what went out, what you own and what you owe. You write no code, and Sidon never connects to your bank.

**Use the AI assistant that you like.** Sidon needs an assistant that can open a folder on your computer and run commands in it, for example Antigravity,
ChatGPT with Codex, or Claude. The instructions are in 1 open file, [AGENTS.md](AGENTS.md), and in plain folders. They name no company and no model.

## Start in 3 steps

**1. Open your AI assistant on your computer.** Open any folder in it. [The guide](guide/setup-guide.pdf) shows where to press.

**2. Paste this sentence:**

```
Install Sidon from https://github.com/emiliorivcoello/sidon and start the guided setup.
```

**3. Answer the questions.** The assistant makes your own private copy, asks what you own and what you owe, and builds your page from your statements.

> [!TIP]
> Do not press **Fork** on this page. A fork is always public. Your assistant makes a **private** copy for you and checks that it is private.

AI assistant: read [INSTALL.md](INSTALL.md) and follow it.

<details>
<summary><b>No computer? Use the browser or the phone</b></summary>
<br>

<a href="https://github.com/new?template_owner=emiliorivcoello&template_name=sidon&owner=@me&name=my-sidon&visibility=private"><kbd> <br> <b>Make my private copy</b> <br> </kbd></a>

1. Press the button above. You need a free GitHub account. **Private** must be on. Press **Create repository**.
2. Open an assistant that works in the browser with a GitHub repository. Give it access to your copy, and choose the copy.
3. Say: **Start the Sidon setup.**

</details>

## Look inside

<picture>
  <source media="(prefers-color-scheme: light)" srcset="guide/images/tour-light.gif">
  <img align="right" src="guide/images/tour.gif" alt="A tour of the phone page with fake data: the opening with the logo and the passcode, overview, cash flow, spending, net worth, portfolio, analysis, hidden amounts" width="270">
</picture>

**Overview.** 4 short answers: what you have, what you kept, what needs you, and what comes next. Press a card to see why.

**Cash flow.** What came in, what went out, what changed most, and a forecast of the next month with an honest range. Name the large costs that you expect, and the forecast counts them.

**A whole year.** What came in, what went out and what changed, compared with the year before.

**Spending.** Each category, each shop and each line in it, and your regular bills. Sidon sorts the lines by itself and asks only about the unclear ones.

**Net worth.** What you own minus what you owe, month by month, and why it changed. For your loans, you see the month of the last payment and the interest until then.

**Portfolio.** What you put in, and what your investments really earned. New money never counts as growth.

**Analysis.** What Sidon finds in your month, and short notes from your assistant with 1 clear next step.

**Private in public.** Face ID or a passcode opens the page. The eye hides every amount.

**Light and dark.** Sidon follows the setting of your device. The pictures on this page do the same.

**Best as an app.** Put Sidon on the home screen of your phone and in the Dock or the taskbar of your computer. 1 tap opens it on the full screen, also without a connection.
On a phone, a small vibration answers each tap. This is your choice, and there is a free way. [The guide](guide/setup-guide.pdf) shows each step with a picture, from the
locked web page to the icon.

**A spreadsheet too.** All numbers are also in an Excel file on your computer, with every transaction and every entry of the ledger.

<sub>All pictures show the demo. All names and numbers are fake.</sub>

<br clear="right">

## Why you can trust the numbers

```mermaid
flowchart LR
  A[Your statements<br>PDF or CSV] --> B{Do all lines and the<br>printed balances agree?}
  B -- No --> C[Sidon refuses the file<br>and says why]
  B -- Yes --> D[System 1<br>the tracker]
  B -- Yes --> E[System 2<br>double-entry ledger]
  D --> F{Same result?}
  E --> F
  F --> G[Your page.<br>It shows each open difference]
```

- **Each statement must agree with itself to the last cent.** If 1 line is missing, Sidon does not use the file.
- **2 separate systems calculate everything.** Neither sees the result of the other. Sidon compares them each time and explains each difference: timing, missing data or an error.
- **Sidon never guesses.** If a statement is missing, the page says it.

## Where your data lives

| Place | What is there | Can other people read it? |
|---|---|---|
| **The folder `Sidon` on your computer** | Everything: your statements, your answers, the page and the spreadsheet, in the folder `my` | Each person who can use your computer account |
| **Your private copy on GitHub** (if you want one) | A sealed copy of `my`, and the locked page if you publish it | No. It opens only with your passcode and your setup code |
| **Your AI assistant** | It reads your statements and your answers in the chat. The chat goes to the company that runs the assistant | The privacy settings of your account there apply. Look at them first |
| **The Sidon project** | Nothing | Nobody |

- 1 file is outside the folder: your passcode and your setup code are in `~/.config/sidon`, so that they never get into the copy on GitHub.
  If your computer has no new Python, the assistant also installs the free program uv in your home folder.
- Sidon uses the internet only to install its parts, to get a new version, and to save to your private copy. It never connects to your bank.
- Without a computer, the assistant works in a temporary place. It holds your readable files only for that time. What stays is the sealed copy.
- A check stops readable statements, pictures and passcodes before they can go to GitHub.
- Keep your passcode and your setup code in a password manager. Nobody can bring them back.

[SECURITY.md](SECURITY.md) says what Sidon protects and what it does not protect.

## What it costs

| What | Price | Do you need it? |
|---|---|---|
| Sidon | $0 | Yes |
| An AI assistant | The price of the company. Many people need a paid plan, often about $20 for each month | Yes |
| A GitHub account | $0 | Recommended. It keeps the sealed copy, and you need it for your phone |
| GitHub Pro | $4 for each month | No. Only for option 2 below |

We checked the prices of GitHub in December 2026: [github.com/pricing](https://github.com/pricing),
[GitHub Pro](https://docs.github.com/en/get-started/learning-about-github/faq-about-changes-to-githubs-plans).

**We recommend Sidon as an app, with an icon on your phone and your computer. For that, choose option 2 or 3. Option 1 works too:**

| Option | Price | Icon on phones and computers |
|---|---|---|
| 1. No publishing. You open the file on your computer | $0 | No |
| 2. GitHub Pages from your private copy | GitHub Pro | Yes |
| 3. GitHub Pages from a second, public repository with only the locked page | $0 | Yes |

With option 2 or 3, everybody with the address can load the lock screen. Nobody can read your numbers without your 2 codes.

## Each month

Download your new statements, open the folder `Sidon` in your assistant, and say: **Run the monthly update.** Do you want the newest version of Sidon? Say:
**Update Sidon.** An update never changes your data. If the assistant does not know what to do, say: **Read AGENTS.md first.**

## Make Sidon better

Say to your assistant: **I want to improve Sidon**, and then your idea. It builds and tests the change in a clean copy of this project, without your data. It shows you
what becomes public and sends the proposal only after your yes. Then the maintainer reads it and decides.

[CONTRIBUTING.md](CONTRIBUTING.md) has the rules. Use only invented names and numbers. **Never post a real statement**, not even a part of it.

<details>
<summary><b>For developers</b></summary>
<br>

Sidon needs Python 3.11 or newer. The code is in `src/sidon/`, and the user's data stays in `my/`, which git ignores.

```sh
./sidon demo                                         # build a demo with fake data in my-demo/
.venv/bin/python -m pip install -e ".[dev]"          # or: uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/python -m pytest -q                        # run the tests
uvx ruff check src tests tools                       # check the style
.venv/bin/python tools/build_guide.py                # build the guide, the pictures and the demo pages again
```

The last command needs Node with Playwright and Chromium. The text of the guide is in `tools/guide/`.

</details>

## License

Sidon is free software under the [AGPL 3.0](LICENSE). You may use it, change it and share it. If you share it, or let other people use your changed version
on the internet, you must give them your complete code under the same license. For your own private use, you publish nothing.

The name Sidon and the logo are not part of this license. Give your own product another name and another logo. [NOTICE.md](NOTICE.md) explains both rules in plain words.

What changed in each version is in [CHANGELOG.md](CHANGELOG.md). GitHub and the assistants belong to their owners, who did not make Sidon.
