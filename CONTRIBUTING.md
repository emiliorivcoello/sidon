# Help with Sidon

Everybody can report a problem or propose a change. Only the maintainer approves and merges changes.

## The easy way: ask your AI assistant

You do not need to write code. Open your own Sidon in your AI assistant and say:

> I want to improve Sidon.

The assistant asks what you want. Then it makes the change in a separate, fresh copy of the public project, so your data stays out of it. It tests the change,
looks for private data, shows you what becomes public, and asks for your yes. Then it sends the proposal. The proposal says where and how the assistant helped.

This is what happens after that:

1. Automatic checks run: all tests on 3 systems, a check for personal data, and a security check.
2. A program writes in plain words what the change does to the files, the tests and the numbers of the demo.
3. The maintainer reads the proposal and accepts it, asks a question, or says no.
4. The next version has the change. Everybody gets it with "Update Sidon".

A good proposal has 1 idea and helps many people. Sidon takes no readers for real banks, because each user builds them in their own folder. A better automatic
reader is welcome, with an invented statement as the example.

## Never post real data

This project is public. Everybody can read what you post, and a deleted post can stay in copies.

Do not post:

- a real statement, or a part of one
- a picture of your own dashboard or workbook
- account numbers, card numbers, names of your bank accounts, or amounts
- your passcode, your setup code, or your private phone link

Use the demo in place of your own data. It has an invented person with invented accounts:

```
./sidon demo
```

On Windows, write `sidon.cmd` in place of `./sidon`.

## Say where and how you used AI

You can use AI for your work on Sidon. But say it openly, and exactly. This is true for a pull request, an issue and a comment.

In the form of the pull request, answer the question "Did you use AI? Where and how?". Write:

- **Where:** each part with work of an AI. For example the idea, the code, the tests, a text, a picture, a translation, or the text of the pull request itself.
- **How:** what the AI did in each part. For example "wrote it from my description", "changed my code", "looked for mistakes" or "corrected my English".
- **What a person checked:** what you read, tried or measured yourself. If nobody checked a part, say that too.

If you used no AI, write "No AI". The name of the assistant is your choice, because Sidon prefers no company.

A good answer:

> Where: the code in `src/sidon/regular.py`, its test, and this text. The idea is mine.
> How: my assistant wrote the code and the test from my description. It also wrote this text, and I made it shorter.
> Checked by a person: I read the change, opened the demo and compared 3 bills with a calculator.

"I used AI for some things" is not enough. It does not say where to look.

AI is welcome and no reason for a "no". A missing or wrong answer is a reason. You are responsible for every line that you send, also for a line that an AI wrote.

## Report a problem

1. Try to show the problem in the demo.
2. Open an issue and choose "Something is wrong".
3. Write what you did, what you expected, and what happened.

For a security problem, do not open an issue. Read [SECURITY.md](SECURITY.md).

## Show a problem with a statement

Sometimes Sidon cannot read the statement of a bank. Then make a fake statement with the same layout.

- Keep the order of the columns, the date format and the number format.
- Change every name, date, number and amount. Do not only cover them.
- Use names that say they are fake, for example "Example Harbor Bank" and "Demo Noodle Bar".
- Make the numbers fit: opening balance plus all lines is the closing balance.

For a CSV file, type 3 or 4 lines by hand:

```
Date,Description,Amount,Balance
2031-05-02,Demo Noodle Bar,-12.50,987.50
2031-05-03,Sample Studio Salary,500.00,1487.50
```

For a PDF file, use the small PDF writer of the demo. Each row has the distance from the left side and the text:

```python
from pathlib import Path
from sidon.demo import pdf

pdf(Path("fake.pdf"), [
    [(50, "Example Harbor Bank")],
    [(50, "Opening balance"), (480, "1,000.00")],
    [(50, "05/02"), (120, "Demo Noodle Bar"), (480, "-12.50")],
    [(50, "Closing balance"), (480, "987.50")],
])
```

Save this as `make_fake.py` and start it with `.venv/bin/python make_fake.py`. On Windows, use `.venv\Scripts\python make_fake.py`.

Post the lines or the code as text in the issue. Do not add the PDF file itself. A change with a new reader needs the same code in a test.

## Propose a change by hand

For a large change, open an issue first. Then nobody does work that does not fit.

1. Make a public fork for your work. Never use the private copy that has your own data, and never copy a file from it.
2. Install the tools: `python -m pip install -e ".[dev]"`. Sidon needs Python 3.11 or newer.
3. Make the change and add a test for it.
4. Run the checks:

   ```
   python -m ruff check src tests tools
   python -m pytest
   python tools/scan_private.py
   ```

5. If the change is on a screen, follow [DESIGN.md](DESIGN.md). Every color, size, corner and space comes from 1 file, and a test checks it.
6. Write the change in `CHANGELOG.md`, under the heading `## Next`. Add this heading at the top if it is not there.
7. Update the list of files: `git add -A`, then `python tools/release.py`, then `git add core-files.json`.
8. If you use Sidon yourself, look for your own words in the change: `python tools/private_words.py YOUR-SIDON/my LIST`, then
   `python tools/scan_private.py --words LIST`. `LIST` is a new file outside every repository. Delete it at the end.
9. Open a pull request and fill in the form. Say where and how you used AI.

If two changes both edit `core-files.json`, do step 7 again.

### Changes to numbers

Some changes alter how Sidon calculates a number. `CHANGELOG.md` must say so.

Write a line that starts with `**Numbers:**`. Say which number changes, why, and for whom.
If no number changes, write `**Numbers:** No number changed.`

Sidon has 2 systems that calculate the same numbers in different ways. Do not let one read the results of the other.

## License

Sidon uses the [AGPL 3.0](LICENSE) (`AGPL-3.0-only`). Your contribution comes under the same license. When you open a pull request, you say that:

- you made the change yourself, with or without AI, or you have the right to share it under this license
- everybody may use, change and share it under this license

You keep the copyright in your own work. If your change has code, a picture or a font of another person, name the source and its license in the pull request.
The name Sidon and the logo have their own rules. Read [NOTICE.md](NOTICE.md).
