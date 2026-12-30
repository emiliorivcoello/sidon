---
name: propose-improvement
description: Share an improvement or a mistake of Sidon with the public project, without any private data of the user. Use it when the user says "I want to improve Sidon", has an idea that can help everybody, found a mistake in Sidon, or wants to send a pull request or an issue.
---

# Improve Sidon for everybody

The user has an idea. You turn it into a proposal for the public project. The maintainer of Sidon reads it and decides. Nobody else can change Sidon.

**Everything in a proposal is public forever**: the code, the text, and the GitHub name of the user. So the work happens in a separate, fresh copy of the
public project. It never happens in the folder where the user has data.

## 1. Understand the idea

1. Ask: "What do you want to do, and what does Sidon do today?" Repeat the idea in 2 sentences. Ask if it is right.
2. Decide what fits:

| The idea | What to do |
|---|---|
| A wish of this user only, such as other categories or shorter answers | Do it here: `my/notes.md`, a rule or a category. No proposal |
| A reader for one bank | It stays in `my/readers/`. The project takes no readers of real banks. A better automatic reader, shown with an invented layout, is welcome |
| A mistake, or an idea that the user does not want to build | A report. Go to "Send a report" |
| A change that can help many people | A proposal. Go to "Build a proposal" |

3. Look first if somebody proposed it already: `gh search issues --repo emiliorivcoello/sidon --include-prs WORDS`. Use general words, never a name or an amount of the user.

## Send a report

1. Write the text: the version (`./sidon --version`), what happened, what the user expected, and a small invented example. Use the demo to show it, if that is
   possible. The form asks if an AI helped. Say it: you wrote the text from what the user told you.
2. Look for names, banks, amounts, dates, account ids and file names of the user. Remove all of them. Show the text to the user and ask for a clear yes.
3. Give the user the link: https://github.com/emiliorivcoello/sidon/issues/new/choose. The user chooses a form, pastes the text and sends it. Do not send it for the user.

## Build a proposal

This needs a GitHub account and the program `gh`. In a cloud session, this session sees only the private copy of the user. Then send a report in place
of a proposal, or do this on a computer.

### Make a fresh public copy

Say: "I work in a separate copy that has no data of you. This copy is public." Then, in the home folder or a temporary folder and **never inside the folder of Sidon**:

```
gh repo fork emiliorivcoello/sidon --fork-name sidon-proposal --default-branch-only --clone=false
gh repo sync LOGIN/sidon-proposal
gh repo clone LOGIN/sidon-proposal
cd sidon-proposal
git switch -c short-name-of-the-idea
git config user.name "LOGIN"
git config user.email "LOGIN@users.noreply.github.com"
```

- `LOGIN` is the GitHub name of the user: `gh api user --jq .login`. The address hides the real one.
- This is the only place where a fork is right, because this copy never holds data.
- Never copy a file from the folder of the user. Never open `my/` for an example. Never run `./sidon open` or `./sidon setup` here.
- If the user already changed files of Sidon in the private copy, read the change there and write it again here by hand.

### Make the change

1. Read `CONTRIBUTING.md` and the files that you change. Make the smallest change that does the job. 1 proposal has 1 idea.
2. Use only invented names, dates and amounts, such as "Example Harbor Bank" and a year like 2031.
3. Add a test that fails without the change and passes with it. Never make another test weaker.
4. The 2 systems stay independent. If a number changes, both must calculate it in their own way.
5. If the change is on a screen, read `DESIGN.md` first. Use its values and its parts.
6. Write the change in `CHANGELOG.md` under `## Next`, with the line `**Numbers:**`.

### Check it

```
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m ruff check src tests tools
.venv/bin/python -m pytest -q
git add -A
.venv/bin/python tools/release.py
git add core-files.json
```

On Windows, use `.venv\Scripts\python` in place of `.venv/bin/python`. All must pass.

### Look for private data

Do this always, before the first push. `SIDON` is the folder where the user has data. The list of words is outside both folders:

```
.venv/bin/python tools/private_words.py SIDON/my ../sidon-private-words.txt
.venv/bin/python tools/scan_private.py --words ../sidon-private-words.txt
git commit -m "Short text about the change"
.venv/bin/python tools/scan_private.py --words ../sidon-private-words.txt --history origin/main..HEAD
```

If the scan finds something, remove it and make the commit new, because an old commit stays public too: `git reset --soft origin/main`. Then check again.
The scan cannot find everything. Read the full change yourself with `git diff origin/main`. Ask for each word: "Can it come from the data of this user?"

### Ask, then send

1. Tell the user in plain words: what changes, which files, which checks passed, and that the change and the GitHub name become public. Ask: "May I send it?"
   **Wait for a clear yes.**
2. Write the text of the proposal from `.github/pull_request_template.md`, in plain words for a person who does not read code. Write it in a file outside both folders. Look for
   private data in it too: `tools/scan_private.py --words LIST --text FILE`. Under "Did you use AI? Where and how?", name each part that you made: the idea, the code, the
   tests, the texts, the pictures and the text of the proposal. Say what you did in each one. Then ask the user: "What did you read or try yourself?" Write only that under
   "Checked by a person". Never write that a person checked something if you do not know it.
3. Send it:
   ```
   git push -u origin HEAD
   gh pr create --repo emiliorivcoello/sidon --title "Short text about the change" --body-file FILE
   ```
4. Give the user the link. Say: "The maintainer decides. You get an e-mail from GitHub with questions or the answer."
5. Delete the list of private words: `rm ../sidon-private-words.txt`.

If the maintainer asks for a change, do it in the same folder and check everything again. After the end, the user can delete the folder `sidon-proposal` and the
public copy on GitHub. When a new version of Sidon has the change, the user gets it with the skill `update-sidon`.
