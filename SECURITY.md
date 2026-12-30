# Security

## Report a security problem

Do not open a public issue. Report it in private:
[open a private report](https://github.com/emiliorivcoello/sidon/security/advisories/new).

Say what you did, what happened, and which version you use. `./sidon --version` shows the version.
Use the demo data. Never send a real statement, a passcode or a setup code.

Only the newest version gets security fixes. `./sidon update` installs it.

## What Sidon protects

- **Your data folder.** Git ignores the folder `my/`. A check stops statements, pictures and passcodes before they go into git.
- **The saved copy.** `sidon save` encrypts your data before it goes into your private repository.
- **The page for your phone.** `sidon publish` encrypts the dashboard. The page shows nothing without your passcode and your setup code.
- **Your bank.** Sidon does not connect to your bank and never needs your bank password.

## What Sidon does not protect

- **Anyone with the link can download the locked page.** They get encrypted data only. The 10-digit passcode alone is not enough to protect it, because a computer can try all passcodes. So the key also needs the setup code, which has 24 random characters.
- **The setup code and the private phone link are secrets.** The private link contains the setup code. Do not send either to another person. Each phone or computer that you set up keeps the setup code in its browser.
- **Your private repository.** Each person and each app with access can download the saved copy. They see encrypted files, their sizes, and the dates of your saves.
- **The environment variables of a cloud session.** If your assistant works in the cloud, they hold your passcode and your setup code. Each person who can open or edit that environment can read them. With access to your private repository too, that person can read all your data.
- **The first setup code of a cloud session stays in the chat.** A cloud session cannot open a window, so Sidon prints a new code there 1 time.
  Each person who can read that chat can see the code. Sidon never prints a code that is in use. A chat never needs your passcode.
- **Your AI assistant reads your files.** When it does the setup or a monthly update, it reads your statements. The text goes to the company that runs the assistant. The privacy settings of your account there apply. Look at them before you start.
- **Your own computer.** The folder `my/` is not encrypted there. Each person who can use your computer account can read it. On your computer, the passcode is in a file outside the repository.
- **Old copies.** A new passcode does not lock copies that already exist. An old page or an old save in the git history still opens with the old passcode.
- **A lost passcode or setup code.** Nobody can bring them back. Keep both in a password manager.

## If private data went into git

1. Make the repository private, if it is public.
2. Stop using the passcode or the key that was in the file. Create a new one.
3. Ask your assistant to remove the file from the full git history. To delete the file is not enough.
