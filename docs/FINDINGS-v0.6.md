# Agent-OS v0.6: what was done about the review findings

Before the v0.6 release, four reviewers looked at the built system: a developer (D-), an IT project manager (P-), an accountant (A-) and a salesperson (S-). They found 60 issues, 15 from each reviewer.

"Fixed" means the issue was changed and then checked, by a test, a render of the page, or both. File paths are under `src/`.

## Fixed

### Git push safety (developer)
- **Push target:** the push goes only to the repository you picked. If a repository on a connected service isn't picked, the push is refused. The remote's fetch address and its single push address must both match the picked repository. `aiosd/gitconn.py` (`norm_remote`, `match_folder`), `aiosd/aiosd.py` (`tool_git_push_branch`, `git_push`).
- **Settings that could redirect a push:** a copy whose settings add `remote.*.pushurl` or an `http.*.extraheader` is refused. The sign-in header is scoped to the repository's own address, and the push runs with `GIT_CONFIG_GLOBAL=/dev/null`. Tested in `gitconn_test` (section 4b).
- **Workflow files:** changes under `.github/workflows`, `.github/actions` or `.gitlab*` always show a card, with a warning, even when a rule would let the push through.
- **Changes after the card:** a snapshot of the copy is taken before the card. If anything changes while the card is open, the push is refused.
- **Card wording:** the card says "The branch main is not touched." and shows the exact address it pushes to.
- **Branch names:** branch names are cleaned until they pass `git check-ref-format`. If one can't be cleaned, it falls back to `ai/changes`.
- **SSH and comments:** SSH key paths are quoted. GitLab merge-request comments go to the merge request, not to an issue with the same number.
- **Stop:** while Stop is on, every git step is refused, reads included.

### Google Workspace (developer, accountant, IT project manager)
- **Sheets card:** before an edit, the card shows the file (with its owner, when it last changed and its link), the full range, and how many filled cells will be overwritten. Each row shows the old and new values. Values go in as plain values, and a value that looks like a formula is flagged and kept as text. If more than one file matches, nothing is changed and the AI is asked which file it means. Limits: 200 rows × 26 columns, and 4,000 characters of doc text. `aiosd/connectors.py` (`sheet_plan`, `find_files`), `aiosd/aiosd.py` (`tool_google_edit`).
- **Undo:** Undo puts back a sheet write if the cells still hold what was written. `aiosd/aiosd.py` (`_undo_sheet`), `aiosd/actionlog.py` (`remote_undo`).
- **Gmail levels:** Gmail now has three levels: Read, draft / Read only / Off. Read only asks Google only for `gmail.readonly`. `aiosd/connectors.py`, `taskdesk/GooglePage.qml`.
- **Reading tabs:** Sheets reading can pick a tab, lists the other tabs, and says when a tab is bigger than what was read.
- **Page wording:** the Google page says the key is kept in a private file that isn't encrypted. It explains that Google's consent page mentions sending but every send still asks you first, and that a cloud model receives what the AI reads. The "Add another Google account" button, which did nothing, is gone.
- **Access page:** reads from connected services now appear in the Access page's activity list. `aiosd/aiosd.py` (`connector_read`).

### Permissions and logging (developer, IT project manager)
- **Test switches:** test-only environment variables now work only with `AIOS_TEST_MODE=1`, and never when the service runs under systemd. `aiosd/gitconn.py`, `aiosd/connectors.py`.
- **Allow once:** "Allow once" no longer skips the card for a task that has read outside text.
- **Always allow:** an "Always allow" line can't be added for a command that isn't plain. A block added later removes matching Always-allow lines. `aiosd/cmdrules.py`.
- **Writer:** Writer refuses drafts and summaries when All apps says Never for Writer, and it logs the documents it reads. Undo the draft now closes only that draft's window. `aiosd/writer.py`, `aiosd/writer_uno.py`.
- **Logged settings:** changes to the git repository list and to the "Remember this?" setting are logged.

### Home and Deck (salesperson, accountant)
- **Home:** "Needs you" comes before "Remember this?", and a remember question isn't counted as something that needs you. The counts on the ring and the chips now agree. `aiosd/homemap.py`, `taskdesk/DeskHome.qml`.
- **Deck cards:** a card that waits for you has no × and shows Review and Don't allow buttons. On other cards the × reads "Hide card (the task keeps running)". The old Closed filter is split into Hidden and Stopped. `taskdesk/DeskDeck.qml`.
- **Deck search:** search understands words like today, yesterday, this week, last week, last month and weekday names.

### Wording and layout (all four reviewers)
- **Code and git page:** says "every push asks you first", recommends fine-grained tokens, and labels the limits button clearly.
- **Routines page:** an empty Routines page now shows three example routines to start from.
- **Picture model note:** the note on the picture model says "usable memory (some goes to graphics)".
- **Calendar:** the event length field is labelled in minutes.
- **Translate:** the language chips have an "Other…" chip for any other language.
- **Action log:** the count tiles no longer cut off their labels at 800 px wide.
- **Demo:** the demo shows readable text instead of filler words.

### Found when booting the ISOs in virtual machines
- **The desk didn't start at all.** The login script sent labwc's log to `~/.local/state`, which didn't exist yet on a fresh live system, so the screen stayed on the text console. The login script now makes that folder first, and the image ships it. A check in `v05_test.py` guards it. `overlay/etc/skel-aios/.bash_profile`, `build/build-iso.sh`.
- **Home sometimes drew its skill buttons and week bars squashed.** They were rebuilt every few seconds, and now and then Qt didn't lay out the new ones. Home now keeps them, only updates their contents, and lays them out with a plain grid and row whose sizes it works out itself, so they can't collapse to zero width. `taskdesk/DeskHome.qml`.
- **On ARM64 with virtio-gpu, the desk sat in a 1280x800 corner of a 1920x1080 screen.** The emulated VM switched to its full size slowly, after the desk had opened at the old size, and the desk didn't follow. The screen step at login now waits for the new size before the desk opens, and the desk compares its own size with the screen every few seconds and fills it again when they differ (at most three tries per screen size). Checked in the VM: the desk fills 1920x1080. Two checks in `v05_test.py` guard it. `aiosd/display.py`, `taskdesk/main.qml`.
- **Two builds signed the skills at the same moment** and one failed (an earlier image got a doubled, still correctly signed, skills list). The builds now take turns. `build/sign-skills.sh`.
- **The welcome window ran off an 800x600 screen.** The model list now scrolls inside the window, and "Look around first" stays on screen. `taskdesk/Welcome.qml`.
- **The self-test now writes the desk's log** (and labwc's and the display log) to the serial port at start, 4 and 10 minutes, so a desk that starts but draws wrongly shows up there. `overlay/opt/aios/bin/aios-selftest`.

## Not changed, for Alex to decide
- **P-1: admin policy lock.** There is no file an administrator can use to lock settings yet. This belongs with the v0.7 policy engine. ADMIN.md lists it under "Not in v0.6".
- **S-5: Home ring as the default.** The ring stays the default view, because it was approved for v0.6.
- **A-10 / S-1: Google sign-in.** Signing in through the browser needs an Agent-OS Google app, which is not in this build. Until Google verifies that app, it is limited to 100 test users, so v0.6 marks Google sign-in as a preview. Users can add their own client ID in the meantime.
