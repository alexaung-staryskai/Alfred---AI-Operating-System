# Agent-OS v0.5: what was done about each tester finding

Ids: D- developer, P- IT project manager, A- accountant (accountant.md item numbers), S- sales (sales.md item numbers).
"Fixed" means changed and checked (by a test, a render of the page, or both). File paths are under `src/`.

## Developer (developer.md)

| Id | Result |
|---|---|
| D-1 | Fixed. Phone and Telegram approvals pass the channel and the check (device name, authenticator code) through `RemoteAdapter.decide`; the action log `how` and the Safety and History rows say "yes, from the phone (Pixel 8, authenticator code)" or "from Telegram". `aiosd/aiosd.py` (Broker.ask `_via`, `channel_how`), `aiosd/phone.py`, `aiosd/telegram.py`, `aiosd/safety.py`. |
| D-2 | Fixed. Actions allowed by a standing setting show "Automatic, your rule" with the rule's name; the matching no longer labels your own presses as the rule. `aiosd/safety.py` (`allowed_words`), `aiosd/actionlog.py`. |
| D-3 | Fixed. History records real outcomes: finished, declined, blocked, failed, stopped, undone, and "Not sent (stopped)" for mail held by Stop; filters Stopped and Failed include them. `aiosd/history.py` (RESULTS, FILTER), `Task._outcome` in `aiosd/aiosd.py`, `taskdesk/HistoryPage.qml`. Tested in v05_test. |
| D-4 | Fixed. aios-stop says every outcome on screen (notify-send, or a foot window when there is none, and always on the terminal), sends the service SIGUSR1 when it doesn't answer, and says plainly that the stop couldn't be confirmed. A refused connection with no service running now really says "isn't running" (urlopen wraps the refusal; that case was missed before). The service handles SIGUSR1 as Stop by "Super+Esc". `overlay/opt/aios/bin/aios-stop`, `aiosd/aiosd.py` main(). Checked by hand with a stand-in notify-send and pgrep, and against a running service. |
| D-5 | Fixed. Fix my PC's network checks run with the host network (still read-only, still in the sandbox otherwise), so they see the real network; `wpctl status` added for sound. `aiosd/sandbox.py` (`build_look` host_net, audio socket), `aiosd/aiosd.py` (NET_CHECKS, READ_ONLY_SUB). |
| D-6 | Fixed. Stop's summary lists only what happened (tasks paused, mail held, typing handed back only when something was typing). `aiosd/safety.py`. |
| D-7 | Fixed. A change already under way when Stop is pressed is named in the summary ("1 change was already under way and will finish: ..."). `aiosd/safety.py`. |
| D-8 | Fixed. Home counts: paused tasks aren't counted as running, chips and header agree, "paused by Stop" shown. `aiosd/aiosd.py` home(), `taskdesk/DeskHome.qml`. |
| D-9 | Fixed. A blocked attachment or protected place says "Blocked: ..." with the reason, not "The user did not allow this". `aiosd/aiosd.py` (`refused_words`). |
| D-10 | Fixed. Line breaks in a subject become spaces when the card is made, so the card shows what will be sent. `aiosd/aiosd.py` tool_mail. |
| D-11 | Fixed. A mail held by Stop is offered again after Resume all ("Send the held mail?"); saying no leaves it unsent and History shows "Not sent (stopped)". `aiosd/aiosd.py` tool_mail, `taskdesk/ApprovalCard.qml`. Tested in v05_test. |
| D-12 | Fixed. Wrong pairing codes count only while a pairing is open, so nobody on the LAN can lock pairing when none is open; Settings > Phone has Clear lock (also clears authenticator locks), logged. `aiosd/phone.py`, `aiosd/totp.py` (`clear_locks`), `/api/phone/clear_lock`, `taskdesk/SettingsPhone.qml`. Tested. |
| D-13 | Fixed. A standing rule is skipped for a task that holds outside text (phone, Telegram, mail), so "changes ask each time" is true. `aiosd/aiosd.py` tool_system. |
| D-14 | Fixed. Any card can be declined from the phone (saying no is safe); approving file, command and install cards stays at the computer. `aiosd/phone.py`; remote_test updated. |
| D-15 | Fixed. Data files are written 0600 and folders 0700. `aiosd/aiosd.py` (`private()`). |
| D-16 | Fixed. The nmcli fallback passes the Wi-Fi password through a passwd-file, not argv. `aiosd/syscontrol.py`. |
| D-17 | Fixed. History search escapes % and _. `aiosd/history.py` (`like_safe`). |
| D-18 | Fixed. Contact names over 120 characters and notes over 1,000 are refused with a sentence; adding an address you already have updates that contact and says so. `aiosd/contacts.py`. Tested in v05_test. |
| D-19 | Fixed. A client that hangs up no longer writes a traceback; one quiet log line. `aiosd/aiosd.py` (`_route_quietly`). |
| D-20 | Fixed. "Actions today" on Safety counts only the AI's actions, not your Stop, Resume and settings changes. `aiosd/safety.py` (USER_KINDS). |
| D-21 | Fixed. History sorts and shows by start time, so the order and the times agree. `aiosd/history.py`. |
| D-22 | Fixed. mode=tunnel (and Telegram's tunnel switch) answer a plain 400 sentence and nothing is saved; an old saved tunnel setting is cleared at start. `aiosd/aiosd.py` (TUNNEL_WORDS). Tested in v05_integration_test. |
| D-23 | Fixed. Add-on sizes have built-in values (voice 190 MB, screen reading 30 MB) until the helper answers, never 0 MB. `aiosd/addons.py`. |
| D-24 | Fixed in code (the skill files are signed and weren't edited): write_file refuses .docx, .xlsx, .pptx, .odt, .pdf and similar with a plain sentence suggesting .txt, .md or .csv. `aiosd/aiosd.py`. Tested in v05_test. |
| D-25 | Fixed. The guard removes a leftover ".com"-style tail after a removed part. `aiosd/guard.py`. Tested. |
| D-26 | Fixed. The label reads "Show the words" for copied text and screen text. `aiosd/aiosd.py`. |
| D-27 | Fixed. "->" became "to"; "That contact isn't in your contacts any more."; duplicate count keys removed; blocked messages quote a shortened title ("The task “...” asked to read"). `aiosd/aiosd.py` (`short_title`). |
| D-28 | Fixed. "Screen reading isn't on this computer yet. Get it in Settings, AI vision and voice, under Screen reading." `aiosd/aiosd.py`; v05_integration_test updated. |
| D-29 | Fixed. system.change and screen.read cards carry a `why`. `aiosd/aiosd.py`. |
| D-30 | Fixed. A capped value says so on the card and in the answer ("150% was asked for. Brightness goes from 1 to 100%, so it would be set to 100%."). `aiosd/aiosd.py` tool_system. |
| D-31 | Fixed. run-v03-test.sh takes AIOS_TEST_CLOUD_PORT and AIOS_TEST_WEB_PORT. `tests/run-v03-test.sh`. |

## IT project manager (itpm.md)

| Id | Result |
|---|---|
| P-1 | Fixed. `README.md` (copied to /opt/aios/docs), `docs/ADMIN.md` and `docs/CONNECTORS.md` updated for v0.5 in plain words: what's new, known limits, Stop, audit rows, phone and Telegram security, mail and invite switches and scopes. |
| P-2 | Fixed. Anywhere shows disabled as "Coming in a later version. Away from home, use Telegram."; the relay, passkey and secure-tunnel claims are gone from Settings > Phone, Settings > Telegram and the bot's messages; the API refuses the tunnel. `taskdesk/SettingsPhone.qml`, `taskdesk/SettingsTelegram.qml`, `aiosd/telegram.py`, `aiosd/phone.py`. |
| P-3 | Fixed. See D-1, D-2; Telegram /stop is logged as "from Telegram", not "You pressed Stop". |
| P-4 | Fixed. See D-3. |
| P-5 | Fixed. Settings > Phone says Same Wi-Fi is plain http, others on the Wi-Fi could read what passes, use it only on a network you trust, and passkeys can't work; the same in ADMIN.md. |
| P-6 | Fixed. See D-4. |
| P-7 | Partly fixed. The Get voice button gives the whole download ("about X MB in all", add-on plus the recommended speech model) and starts both; one recommendation by language. Not fixed: the real add-on pack download couldn't be tested here (no network) and the pack index has no version floor. Known limit: the voice and screen-reading packs must be published and tried before release; until then they are tested only against a stand-in. |
| P-8 | Fixed. Clear lock in Settings > Phone. See D-12. |
| P-9 | Fixed. See D-5. |
| P-10 | Fixed. See D-6. |
| P-11 | Fixed. While stopped, Needs-you items say "Paused by Stop. Press Resume all to answer it." with no buttons, running tasks show Frozen, and the request box says the AI is stopped. `taskdesk/DeskHome.qml`. |
| P-12 | Fixed. See D-8. |
| P-13 | Fixed. Every page renders usable at 1067x800 and not broken at 800x600 in both themes (checked by rendering each page): compact top bar, Home columns, Safety table, History, Action log, Settings list, stacked approval cards in one scrolling column. |
| P-14 | Not fixed: needs real hardware and services. Known limit: real models, Wi-Fi, Google, Microsoft, Zoom and Telegram were tested only against stand-ins (stated in README). |
| P-15 | Not fixed: a big feature. Known limit: no fleet policy, central logs or single sign-on in v0.5; each computer is set up on its own (ADMIN.md). |
| P-16 | Fixed. See D-15. |
| P-17 | Fixed. See D-13 and D-14; the Phone tab's can and can't lists say what the phone can approve, that any card can be declined, and that file and command cards wait for the computer. |
| P-18 | Fixed. See D-20. |
| P-19 | Fixed. See D-28. |
| P-20 | Fixed. See D-26, D-27. |
| P-21 | Fixed. Paths on the Folders page are on their own rows (checked by render). |

## Accountant (accountant.md)

| Id | Result |
|---|---|
| A-1 | Fixed. The desk shows "Sending to X in N s" with Undo for the whole window; Undo calls POST /api/tasks/<id>/undo_send and says "Undone. The mail wasn't sent, and nothing left this computer.", or the clear too-late message. `taskdesk/main.qml` (undoBar), `aiosd/aiosd.py` undo_send. |
| A-2 | Fixed. Settings > Privacy and connectors has "Allow sending mail" and "Allow answering invites" switches per connector, off by default, with Connect again when the service must grant more; the note and the "(read only)" label change with them. `taskdesk/SettingsPage.qml`, `aiosd/connectors.py`. |
| A-3 | Fixed. The card shows the full warning in an amber box; on Home a warned mail has no one-click Send (Review is the main button). `taskdesk/ApprovalCard.qml`, `taskdesk/DeskHome.qml`. |
| A-4 | Fixed. See D-11, D-3. |
| A-5 | Fixed. File edits default to "Allow once". `taskdesk/AccessCard.qml`. |
| A-6 | Fixed. A path already allowed in the task isn't asked again (logged "already allowed in this task"), and paths show as ~/... on cards, Safety and History. `aiosd/aiosd.py` read_file/list_folder, Task.step. |
| A-7 | Fixed. An outgoing mail that announces new or changed bank details gets the payee-change warning on the card, on Home, on the phone and in Telegram; "attached" with no attachment gets a hint. `aiosd/aiosd.py` tool_mail. |
| A-8 | Fixed. See P-13. |
| A-9 | Fixed. Undo on the Safety page asks "Undo this action?" naming the action first. `taskdesk/SafetyPage.qml`. |
| A-10 | Fixed. No draft is claimed: the button is "Don't send" and the words say the mail wasn't sent. `aiosd/telegram.py`, `aiosd/web/phone/app.js`. |
| A-11 | Not fixed: a ready-made app ID needs a published, verified Google app. Known limit: connecting Gmail still needs your own client ID from Google's console (CONNECTORS.md explains the steps, including test users and the restricted send permission). |
| A-12 | Fixed. See P-7 (one total, one recommendation, one step). |
| A-13 | Fixed. See D-6. |
| A-14 | Fixed. See D-9. |
| A-15 | Fixed. Date columns are skipped with no "check by hand" warning. `aiosd/filetools.py`. Tested. |
| A-16 | Fixed. Single files read "Read <file>" / "Change <file>"; a finished task's grant says "task finished; works again only if you reply to it"; a held mail isn't shown as sent. `taskdesk/AccessPage.qml`. |
| A-17 | Fixed. See D-8. |
| A-18 | Fixed. The parse error reads "The AI's answer couldn't be turned into notes. The transcript is kept, and the notes are tried again."; the meeting card has a switch to save the notes only, without the transcript. `aiosd/voice.py`, `taskdesk/main.qml`. |
| A-19 | Fixed. History search also looks in the task's action log rows, so an invite answer is found by the meeting's name. `aiosd/history.py`. |
| A-20 | Partly fixed. The Phone banner now reads "Phone reach is ready." Not fixed: the Voice add-on parts list comes from the add-on helper (program names with plain words beside them), the Access page's never-offered list stays (it is the exact list an admin needs), and sandbox limits stay on Privacy. Known limit: a few screens still name programs or paths. |
| A-21 | Fixed. See A-6. |
| A-22 | Fixed. The label is "Meetings", which fits. `taskdesk/DeskHome.qml`. |

## Sales (sales.md)

| Id | Result |
|---|---|
| S-1 | Fixed. Authenticator setup is in Settings > Phone ("Approvals need a code"), shared with Telegram. `taskdesk/TotpSetup.qml`, `taskdesk/SettingsPhone.qml`, `taskdesk/SettingsTelegram.qml`. |
| S-2 | Fixed. See P-2, D-22; Telegram's status depends only on Telegram. |
| S-3 | Fixed. The invite card shows "Overlaps <title> <time>" in amber and proposes no answer (three plain buttons and a note); Home shows the clash with no quick Accept. `aiosd/aiosd.py` tool_invite, `taskdesk/ApprovalCard.qml`, `taskdesk/DeskHome.qml`. |
| S-4 | Fixed. Telegram mail cards always show the mail text. `aiosd/telegram.py`; remote_test updated. |
| S-5 | Fixed. See A-10. |
| S-6 | Partly fixed: any card can now be declined from the phone. Not fixed: approving web searches and file reads from the phone. Known limit: those approvals wait for the computer, and the phone says "This one needs you at the computer." |
| S-7 | Fixed. Settings > Phone shows http://<LAN-IP>:8790 next to the pairing code, with the plain-http note. `aiosd/aiosd.py` (`lan_url`), `taskdesk/SettingsPhone.qml`. Tested. |
| S-8 | Not fixed: needs language packs in the add-on. Known limit: screen reading is English only (README). |
| S-9 | Fixed. See P-7. |
| S-10 | Partly fixed: the meeting card sits low on the screen so Needs you and Running now stay visible, and the error wording is fixed. Not fixed: action items aren't turned into reminders, events or mail drafts. Known limit (README). |
| S-11 | Fixed. See A-1, A-2, A-3, A-7. |
| S-12 | Fixed. Home's Coming up covers today and tomorrow. `aiosd/aiosd.py` home(). |
| S-13 | Fixed. The phone's offline screen says first to check that the phone is on the same Wi-Fi. `aiosd/web/phone/index.html`, `app.js`. |
| S-14 | Fixed. Telegram's wording no longer mentions passkeys or a tunnel, and says what works (authenticator code, Decline any card, /stop). `aiosd/telegram.py`, `taskdesk/SettingsTelegram.qml`. |
| S-15 | Fixed. Phones are named by browser and system, duplicate names get 2, 3..., and Settings > Phone has Rename and Unpair. `aiosd/phone.py`, `/api/phone/rename`. Tested. |
| S-16 | Fixed. See A-2; the connector-read card says "Reading changes nothing there." |
| S-17 | Fixed. Cards that don't fit in one row stack in one centred, scrolling column. `taskdesk/main.qml`. Checked by render at 800x600. |
| S-18 | Fixed. "Phone reach is ready." |
| S-19 | Not fixed: needs a remembered-language setting and its chips. Known limit: the Translate chip always starts with English as the target; type another language in the box. |
| S-20 | Fixed. Settings > Telegram shows the "Send this to your bot" link. `taskdesk/SettingsTelegram.qml`. |
