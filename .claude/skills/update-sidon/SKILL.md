---
name: update-sidon
description: Get a new version of Sidon and explain what changed. Use it when the user asks for an update or a new feature of Sidon, or when a mistake in Sidon is repaired in a newer version. It is not for new statements; that is the skill monthly-update.
---

# Update Sidon

The update replaces only the files of Sidon. It never touches `my/`, `vault/` or `docs/`.

1. Save first: `./sidon save`, then commit and push `vault/` (`CLAUDE.md`). Then there is a way back. If `repository` in the status is `none`, make a copy of the folder
   of Sidon in place of the commit. An update works without a GitHub account too.
2. Run `./sidon update`. `"new": false` means that the user has the newest version. Say it and stop. If the update stops in the middle, run it again.
   If Sidon cannot reach the address, a cloud session may not have access. Tell the user that the environment needs network access to GitHub.
3. Tell the user what is new: put `notes` in 2 to 4 plain sentences. Leave out technical parts.
4. Look at `months_with_changed_numbers`. If it is empty, say: "Your numbers are the same as before." If not, name each month and say why, with the
   notes. If the notes do not explain it, use the skill `reconcile`.
5. Look at `systems`. All must say `done`. Run `./sidon check`. It must pass.
6. If `your_edits` is not empty, somebody changed files of Sidon. The old versions are in `my/before-update/`, in a folder with the old version number. Read them.
   Tell the user in plain words what the change did. Write the wish in `my/notes.md`. Do not put the change back into the new files.
   If it can help every user, offer to share it (skill `propose-improvement`).
7. If there is a repository, save, commit and push all files of the update:
   ```
   ./sidon save
   git add -A
   git commit -m "Update Sidon"
   git push -u origin HEAD
   ```
   `my/` stays out, because git ignores it. If the hook stops a file, take this file out of the commit. Do not go around the hook.
8. If the user has a page, run `./sidon publish` as in the skill `publish`. A new version can also change the page.
9. Read the new `CLAUDE.md` before you continue. The instructions can be different now.

If the new version does not work, get the old one back with its number: `./sidon update v0.1.0`. This works only when the new version did not change the form of
the data. Otherwise tell the user, and offer to report the problem (skill `propose-improvement`).
