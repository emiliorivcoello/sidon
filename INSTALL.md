# Install Sidon: the steps for the AI assistant

You are the AI assistant of a person. The person asked you to install Sidon and to start the guided setup. This person does not write code. Follow these steps in
their order. They are for every assistant that can read files and run commands. Do every step that you can do yourself.

Are you a person? Then read the [step-by-step guide](guide/setup-guide.pdf). It shows the 1 sentence that you give to your assistant.

## Rules for every step

- Before you run a command, say in 1 short sentence what it does and why. Do not show the output, unless it helps.
- Before you install a program, say its name, who makes it, and why Sidon needs it. Install nothing without saying so.
- Never press **Fork** or make a fork. A fork of a public repository is always public.
- Never make a public copy.
- Take no statement, no account name and no amount before step 3 or step 4 is complete.
- Never use `sudo`. If a program needs the password of the computer, the person installs it from the official page.
- Never ask for a GitHub password, a token or a passcode in the chat.
- If a step fails, look at "When something fails" below. Do not skip a check.

In the commands, `LOGIN` is the GitHub name of the person. Replace it. If the copy has another name, replace `my-sidon` too. On Windows, use `sidon.cmd` in place of `./sidon`.

## Step 0: look at the place first

1. Do you run on the computer of the person, or on a temporary computer of your service? If you are not sure, ask: "Do you use me in an app on your computer, or in the
   browser or on the phone?" If you run on a temporary computer, this is a cloud session. Go to "In a cloud session" below.
2. Look for Sidon in this folder, in the folder `Sidon` in it, and in the folder `Sidon` in the home folder. Sidon is there if the folder has
   the files `sidon` and `core-files.json`. If Sidon is there, do not install it again. Run `git remote get-url origin` in that folder:
   - It shows an address of the person, or no address: go to step 6 and continue the setup.
   - It shows `emiliorivcoello/sidon`: this is the public project, not a copy of the person. Put no data there. Go to step 1 and use another folder.

## Step 1: say what happens and ask 1 question

Say these 2 sentences: "I install Sidon in its own folder on this computer. Then I ask what you own and what you owe, you drop your statements in 1 place,
and I build your dashboard."

Then ask only this question, and wait for the answer:

> Do you have a GitHub account? A free one is enough. It keeps a sealed copy of your data and lets you use Sidon on your phone. Without it,
> Sidon works on this computer only.

- **Yes:** do step 2, step 3 and step 5.
- **No, but I want one:** the person creates it at https://github.com/signup. Wait. Then do step 2, step 3 and step 5.
- **No:** do step 2, step 4 and step 5.

## Step 2: choose the place

The new folder has the name `Sidon`. Put it in the present folder. Use the home folder in place of it if 1 of these is true:

- The present folder is in a git repository: `git rev-parse --show-toplevel` prints a path.
- The present folder, or a folder above it, has a file with instructions for AI assistants. Such a file can hide the rules of Sidon.
- The present folder is in iCloud Drive, OneDrive, Dropbox or Google Drive. The path shows it. On a Mac, **Desktop** and **Documents** can be
  in iCloud Drive too: then the folder `~/Library/Mobile Documents/com~apple~CloudDocs/Documents` exists.

Say why in 1 sentence, for example: "These services copy your readable files to the internet, so I put Sidon in your home folder."

Go to that folder. Start each command of step 3 or step 4 there. If a folder `Sidon` is already there and it is not Sidon, ask the person
for another name.

## Step 3: with a GitHub account

### Get the GitHub program

1. Run `git --version`. If a Mac opens a window for the developer tools, the person presses **Install** and waits until it is done. On Windows
   without git: `winget install --id Git.Git --source winget`.
2. Run `gh auth status`. If `gh` is missing, install it. It is the official program of GitHub, and it is free:
   - Mac with Homebrew: `brew install gh`
   - Windows: `winget install --id GitHub.cli --source winget`
   - Other: take the archive for this system from https://github.com/cli/cli/releases/latest and copy `bin/gh` from it to `~/.local/bin/gh`.
     This needs no password. Or the person installs it from https://cli.github.com.

   This session can still not find a new program. Then use its full path, for example `~/.local/bin/gh` or
   `"C:\Program Files\GitHub CLI\gh.exe"`.
3. If `gh auth status` shows an account, go to "Make the private copy". If not, the person signs in:

   ```
   gh auth login --hostname github.com --git-protocol https --scopes workflow --web
   ```

   This command waits for the person, so run it in the background and read its output. It prints a code with 8 characters. Say: "Open
   https://github.com/login/device, sign in, type this code, and press the green button." Give the code. Wait until the command says
   `Logged in as`. `workflow` is necessary because an update of Sidon can bring new automatic checks.
4. Run `gh auth setup-git --hostname github.com`. Without it, git cannot save to the private copy.

Does this not work? Use "The private copy in the browser" below.

### Make the private copy

1. Get the name of the person: `gh api user --jq .login`. This is `LOGIN`.
2. Look if the name is free: `gh api repos/LOGIN/my-sidon --jq .full_name`. "Not Found" means that it is free.
   - The name exists, and `gh api repos/LOGIN/my-sidon/contents/core-files.json --jq .name` prints `core-files.json`: the person already has a
     private copy. Do not make a second one. Say it, run `gh repo clone LOGIN/my-sidon Sidon`, and do the check below. If the copy has a folder
     `vault`, the person has saved data. Then follow "New computer" in the skill `setup` in step 6.
   - The name exists for something else: use `my-sidon-2`. Do not ask.
3. Make the copy from the template. Then give the folder its simple name:

   ```
   gh repo create my-sidon --private --template emiliorivcoello/sidon --clone
   mv my-sidon Sidon
   ls Sidon/sidon Sidon/AGENTS.md
   ```

   GitHub needs some seconds to fill the new copy. If the files are not there, wait 10 seconds and run `gh repo clone LOGIN/my-sidon Sidon`.

### Check that it is private

Do this always, before any data:

```
gh api repos/LOGIN/my-sidon --jq .private
git -C Sidon remote get-url origin
```

The first line must be `true`. The second line must show the address of the person, not `emiliorivcoello/sidon`. Say: "Your copy is private. Only you can
see it."

**If the first line is not `true`: stop. Take no data.** Tell the person. The person makes the copy private on GitHub: **Settings**, **Danger
Zone**, **Change visibility**. Then do the check again.

At the end, give git a name for this folder. Do this only if `git -C Sidon config user.email` prints nothing:

```
git -C Sidon config user.name "LOGIN"
git -C Sidon config user.email "LOGIN@users.noreply.github.com"
```

This is an address of GitHub that hides the real one. Go to step 5.

### The private copy in the browser

Use this if `gh` does not work. Give the person this link. It has everything filled in:

https://github.com/new?template_owner=emiliorivcoello&template_name=sidon&owner=@me&name=my-sidon&visibility=private

1. Say: "Open this link. **Private** must be on. Press **Create repository**."
2. Ask: "Do you see the word **Private** next to the name on the new page?" If the answer is no: stop. Take no data.
3. Ask for the address of the new page. Run `git clone https://github.com/LOGIN/my-sidon.git Sidon`. A window can ask the person to sign in.
4. If git cannot sign in, the person installs GitHub Desktop from https://desktop.github.com, and presses **Code** and **Open with GitHub
   Desktop** on the page of the copy. In this way, the person presses **Push origin** in GitHub Desktop after each save.

## Step 4: without a GitHub account

Get the newest version, and remove its connection to GitHub:

```
git clone https://github.com/emiliorivcoello/sidon.git Sidon
git -C Sidon remote remove origin
git -C Sidon remote
```

The last command must print nothing. Now nothing can go to the public project by mistake.

If git is missing or does not work, get the same files as an archive:

```
curl -fsSLo sidon.tar.gz https://github.com/emiliorivcoello/sidon/archive/refs/heads/main.tar.gz
tar -xzf sidon.tar.gz
mv sidon-main Sidon
rm sidon.tar.gz
```

In Windows PowerShell, write `curl.exe` in place of `curl`.

Say 1 time: "Your data stays only on this computer. Make a backup of the folder Sidon, for example on a USB drive. Updates work as with an account. You can add
a private copy on GitHub later." There is no repository on GitHub here, so the rule "make sure that the repository is private" has nothing to check, and "commit
and push" does not apply.

## Step 5: start Sidon

```
cd Sidon
./sidon status
```

The first start installs what Sidon needs, inside this folder. It can take some minutes. It is good when the output has `"next": "sidon setup"`
or `"next": "sidon open"`.

If it says that Sidon needs Python 3.11 or newer, install uv. It is a free program of the company Astral, and it brings its own Python.
It needs no password:

- Mac and Linux:

  ```
  curl -LsSf https://astral.sh/uv/install.sh | sh
  PATH="$HOME/.local/bin:$PATH" ./sidon status
  ```
- Windows, in PowerShell and in the folder `Sidon`:

  ```
  irm https://astral.sh/uv/install.ps1 | iex
  & "$env:USERPROFILE\.local\bin\uv.exe" venv --python 3.13 .venv
  .\sidon.cmd status
  ```

## Step 6: start the guided setup now

Stay in this session, although it started in another folder. The person does not open a new chat.

1. Read `AGENTS.md` in the folder `Sidon`. From now on, all its rules apply. Read `my/notes.md` and `my/decisions.md` too, if they exist.
2. Read `.agents/skills/setup/SKILL.md` in the folder `Sidon`, and follow it from the start. This session does not know the skills of that folder, so open
   the other files in `.agents/skills/` by yourself when you need them.
3. Run every command in the folder `Sidon`. Put files of the person only in `Sidon/my`.
4. Run `./sidon status`. `repository` must be `the user's own copy` or `none`. If it is `the public Sidon repository`, stop and go back to step 3.
5. Say where the folder is, and say: "Next time, open the folder Sidon in your assistant and say: Run the monthly update."
6. If the person stops before the end, say: "To go on, open the folder Sidon in your assistant and say: Continue the Sidon setup."

Work directly in the folder `Sidon`. Some assistants can work in a **worktree** or in a sandbox copy. That is a second folder without the data, so it must be off for `Sidon`.
If this is a setting of your program, tell the person where it is.

## In a cloud session

A cloud session is temporary, so it needs the private copy first. Do not install Sidon here, and take no data here.

1. If this session already has a copy of Sidon, look at `git remote get-url origin`. If it does not show `emiliorivcoello/sidon`, this is the copy of the
   person. Check that it is private, as `AGENTS.md` says. Then go to step 6.
2. If not, say: "Make your private copy with this link. **Private** must be on. Press **Create repository**."

   https://github.com/new?template_owner=emiliorivcoello&template_name=sidon&owner=@me&name=my-sidon&visibility=private

   A free GitHub account is necessary for this. Without one, the person can install Sidon on a computer.
3. Tell the person how your service gets access to a repository on GitHub. The access must be for my-sidon only, not for all repositories. On GitHub, the choice has the name
   **Only select repositories**.
4. Your cloud environment must give Sidon 2 things: the internet, at least for the installation, and environment variables that the session itself can read. If 1 of them is off, tell the
   person where to turn it on. If your service cannot do it, say it. Then the person can install Sidon on a computer.
5. Say: "Start a new session with the repository my-sidon, and say: Start the Sidon setup."

## When something fails

| What you see | What to do |
|---|---|
| `Name already exists on this account` | Look again at number 2 of "Make the private copy" |
| `gh` says that `emiliorivcoello/sidon` is not a template | Use the link in "The private copy in the browser" |
| The clone is empty, or the branch is not found | Wait 10 seconds and get the copy again. Try 3 times |
| `The value of the GH_TOKEN environment variable is being used` | A token is set on this computer. Ask the person if you may use this account |
| A push is refused, and the text names `workflow` | `gh auth refresh --hostname github.com --scopes workflow`, in the background, as in the sign-in |
| `Sidon could not install what it needs` | Check the internet connection. Your program can also block the internet for commands: ask the person to allow it. Then run `./sidon status` again |
| `Permission denied` for `./sidon` | `sh ./sidon status` |
| The person reached a limit of the assistant, or needs a paid plan for it | Say it. Sidon keeps each answer, so the person can go on later |
| Something else | Say in plain words what failed. Say that no data left the computer. Ask if you may try the next way in this file |

If the person wants to stop, say which folder and which programs are new. Remove nothing without a clear yes.
