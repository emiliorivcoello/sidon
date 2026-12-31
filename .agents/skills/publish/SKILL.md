---
name: publish
description: Put the locked Sidon dashboard on a web page, a phone or a computer, or give it to the user as a file. Use it when the user wants to see the dashboard on a phone, wants a link, a bookmark or an app icon on the home screen, the Dock or the taskbar, wants Face ID or a fingerprint, asks about GitHub Pages, or asks who can open the page.
---

# Publish the locked page

`./sidon publish` locks the dashboard with the passcode and the setup code. The page shows nothing without both.

Tell the user before the first time: "Anyone who has the address can load the locked page, but it shows only a keypad. Your numbers open only with your
setup code and your passcode together. The address contains your GitHub name." **Ask for a clear yes before the first publish**, and before each change
of the place. After that, publish with each update without asking.

If an error is open or a system failed, `./sidon publish` stops and says why. Read the reason to the user, and correct it with the skill `reconcile`. If the user does not
want to wait, ask: "The page will show this open error. Publish it anyway?" Only after a yes, run the same command with `--anyway`. If Sidon says that the data is newer
than the page, run `./sidon refresh` and publish again, without a question.

## Choose the place

Ask one question: "Do you want your dashboard as a web page, with an icon on your phone and your computer?" Recommend it: it is the best way to use Sidon. But it is the choice of
the user. An icon needs a web address, so option 1 is not enough for it.

Do as much as you can yourself. If `gh auth status` says that you are signed in to GitHub as the user, you can make the second repository and turn on Pages
with the commands below. Then the user only says yes, opens the address and adds the icon.

| Option | For whom | Cost |
|---|---|---|
| 1. No publishing | The user looks at the dashboard on the computer, or gets the locked page as a file | Free |
| 2. GitHub Pages from the private copy | A phone and a computer, and the least work | GitHub Pro, $4 for each month |
| 3. GitHub Pages from a second, public repository that holds only the locked page | A phone and a computer, without a paid plan | Free |

Recommend option 3 to a user with a free GitHub account. Options 2 and 3 need a GitHub account. If `repository` in the status is `none`, the user
can still use option 3 with a new account, or stay with option 1. If the user asks why option 2 has a price: GitHub publishes a page from a private
repository only with a paid plan. The price of option 3 is that people can also see the old versions of the locked page and the days of the updates. Write the choice in `my/notes.md`, with the address and the name of the second repository.

**Option 1.** On a computer, open `my/dashboard.html`. In a cloud session, run `./sidon publish --to /tmp/sidon-page` and give the user the file
`/tmp/sidon-page/index.html`. It opens in a browser on a computer.

**Option 2.** First, the user gets GitHub Pro, if the account is a free one. Say the price before the first step: "$4 for each month. GitHub shows the exact price before
you pay." Never type or ask for payment data. Give these steps one by one:
- On GitHub, press your picture, then **Settings**. Press **Billing & Licensing**, then **Licensing**.
- Next to **Current plan**, press **Upgrade**. At **Pro**, press **Upgrade to Pro**.
- Choose to pay each month or each year. Fill in the address and the card. Look at the price, and press **Upgrade my account**.

Then:
1. `./sidon refresh`, then `./sidon publish`. It writes the folder `docs/`.
2. `git add docs`. Then run the guard: `python3 src/sidon/guard.py --staged`. It must print nothing.
3. `git commit -m "Save data"`, and push. The page must be on the main branch (see "End of every work step" in `AGENTS.md`).
4. The user opens the repository on GitHub: **Settings**, then **Pages**. Under **Branch**, choose `main` and the folder `/docs`. Press **Save**.
   Or run `gh api -X POST repos/ACCOUNT/REPOSITORY/pages -f "source[branch]=main" -f "source[path]=/docs"`. If GitHub asks for an upgrade, the plan is not a paid
   one. Use option 3.
5. After some minutes, the same page shows the address. It looks like `https://ACCOUNT.github.io/REPOSITORY/`.

**Option 3.**
1. The user makes a new repository on GitHub: **New repository**, a name that says nothing about money, **Public**, **Create repository**. If `gh` works here, do it for the
   user after a clear yes: `gh repo create NAME --public --clone`, in the folder next to Sidon.
2. Get it in a folder next to Sidon, never inside it. In a cloud session, the user must add this repository to the session first.
3. `./sidon refresh`, then `./sidon publish --to ../my-page`. Sidon locks the page, opens it again as a test, and runs the guard on it. It refuses a folder that holds
   other files.
4. `git -C ../my-page branch -M main`, `git -C ../my-page add -A`, `git -C ../my-page commit -m "Update the page"`, and `git -C ../my-page push -u origin HEAD`.
5. Turn on Pages: `gh api -X POST repos/ACCOUNT/NAME/pages -f "source[branch]=main" -f "source[path]=/"`. If that does not work, the user opens the second
   repository on GitHub: **Settings**, **Pages**, branch `main`, folder `/ (root)`, **Save**.
6. After some minutes, `gh api repos/ACCOUNT/NAME/pages --jq .html_url` or the same page on GitHub shows the address. Open it to see if the keypad is there.

Never make the repository with `vault/` public. Never copy `my/dashboard.html` to a place that is published.

## Put it on the phone and the computer

Lead the user through this. Give 1 step, wait for the answer, then give the next one. Ask first: "Where do you want the icon: on an iPhone, an Android phone, a Mac or a
Windows computer?" Do each one that the user names. Step 8 of `guide/setup-guide.html` has a picture of each step.

The user needs the setup code on the phone. The best way is a password manager that is also on the phone. If there is none, run `./sidon passcode code` on the computer. A window
shows the code, and the code is in the clipboard. Say: "Send it only to yourself, for example with AirDrop. Nobody else may get it."

**iPhone**
1. Open the address of the page in **Safari**. Type nothing there yet.
2. Open **Share**. On iOS 27, press the button at the left end of the address first. On iOS 26, press the 3 dots at the right of the address first. On older versions, the
   Share button is in the bar. It is a square with an arrow.
3. Go down in the list and press **Add to Home Screen**. If it is not there, press **View More**, or **Edit Actions** at the end of the list.
4. Turn on **Open as Web App**, if there is a switch. Press **Add**.
5. Open the new icon. Paste the setup code and press **Continue**. Then type the passcode. The app has its own memory, so it asks for the setup code 1 time, also if the user
   opened the page in Safari before.

**Android**
1. Open the address of the page in **Chrome**. Press the menu with the 3 dots.
2. Press **Add to Home screen**. In some versions the name is **Install and create shortcut**. Then press **Install**.
3. Open the new icon. Paste the setup code and press **Continue**. Then type the passcode.

**Mac with Safari** (macOS Sonoma 14 or newer)
1. Open the address of the page in **Safari**.
2. Press **Share**, then **Add to Dock**. Or open the menu **File** and press **Add to Dock**.
3. Keep the name **Sidon** and press **Add**. The icon is in the Dock.

**Mac or Windows with Chrome or Edge**
1. Open the address of the page.
2. In Chrome, press the 3 dots, **Cast, save, and share**, then **Install page as app**. In Edge, press the 3 dots, **More tools**, **Apps**, then **Install this site as an app**.
   Both can also show an **Install** icon at the end of the address.
3. Press **Install**. On Windows, press the icon in the taskbar with the right mouse button, then **Pin to taskbar**. On a Mac, do the same in the Dock: **Options**, **Keep in Dock**.

**Only a bookmark**
1. Open the address of the page. Press Command and D on a Mac, or Ctrl and D on Windows. Type the name **Sidon** and press **Done** or **Add**.
2. On an iPhone, open **Share** and press **Add Bookmark**. In Chrome on Android, open the menu and press the star.
3. Say: "Safari forgets the setup code when you do not open the page for 7 days of use. Then you paste it again. An icon does not have this problem."

The first time, each computer asks for the setup code. On the computer where Sidon lives, `./sidon passcode link ADDRESS` is shorter: a window shows a private link that brings the setup code along. The command never prints the code in the chat.

**Face ID, Touch ID or a fingerprint.** After the first passcode, the page asks if the user wants to use it. Say: "Press the button to turn it on. The passcode always works too." On an
iPhone, turn it on in the app on the home screen, not only in Safari. The button at the end of the dashboard turns it on or off later. If the page does not
ask, this phone or browser cannot do it. Then the passcode is the only way.

**The eye** next to the month hides every amount. To see them again, the user needs Face ID or the passcode.

**The opening and the vibration.** The logo shows the way: the mark, the passcode, the mark that fills, and the name. A tap ends it. With **Reduce Motion** on the
phone, there is no opening. A small vibration answers each tap. An iPhone needs iOS 17.4 or newer and **Settings**, **Sounds & Haptics**, **System Haptics**. Android needs
Chrome. Firefox, an iPad and a computer give no vibration. Everything else works without it.

At the end, ask: "Do you see your dashboard on the phone, and on the computer?" Do not call it finished before the user says yes.

## Problems

- "Wrong passcode" with the correct passcode: the setup code on this device is wrong. Press **New code** on the keypad and paste the code again. With Face ID, this key comes after 3 wrong tries.
- "Your passcode changed": Face ID still has the old passcode. Type the new passcode 1 time.
- Old numbers: the push is not on the main branch yet, or GitHub needs some more minutes. Open the page again with a connection.
- The page shows "404": GitHub Pages is not on, or it needs some more minutes.
- The user wants no page any more: **Settings**, **Pages**, **Unpublish site**. For option 3, the user can delete the second repository.
- The user lost the phone: change the passcode with `--new-code` (skill `setup`, "Change the passcode") and publish again. Then the phone opens no new version of the page.
- Someone else knows the passcode **and** the setup code: old versions of the page stay in the history of the repository and still open with them. For option 3, delete the
  second repository and make a new one. Change the passcode with `--new-code`.
