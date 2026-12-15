# Svareon v0.8: what changed for security

This page adds to [SECURITY-v0.7](SECURITY-v0.7.md), which still describes the locked system prompt, the injection
guard and policies. It lists what v0.8 closes, what it adds, and the routes that are still open.

## Closed in v0.8

| v0.7 open route | v0.8 |
| --- | --- |
| The live system's `aios` account had the password `aios` and could use sudo without a password | The live system makes a **random password at every start** (`aios-live-setup.service`) and has **no password-free sudo**. Root helpers (install, add-ons, the locked store, Thunderbird from the Snap Store) run through `pkexec` with Svareon's own polkit actions (`org.svareon.system.policy`). An installed computer asks you to **choose your computer password** on first start, before anything else; it is never shown to the AI and never logged |
| App permissions and "Always" OKs were rows in the service's own database | "Always" OKs, MCP tools that run without asking, and APIs allowed to make changes live in the **locked store** (area `grants`). Each new one asks for the computer password; taking one back doesn't. The service's own copies can only make things stricter. On the first start of 0.8 the old ones are switched off and listed under "Kept from before", to keep with one password save |
| Any program with the service's key could call the settings and permission endpoints | Those endpoints answer **only the desk**: each call needs the desk's own key for this start (header `X-AIOS-Desk`, file mode 0600) and, on a real computer, the program on the other end must be the desk itself. The `ai` command, Stop, the AI's tools, sandboxed commands and connectors are refused and logged |

## New in v0.8

- **Mail folder guard.** The AI can't read, copy or list Thunderbird's mail folders (local, Flatpak and Snap places);
  mail reaches it only through the Svareon add-on, which searches and drafts and never sends.
- **The AI terminal hides secrets** before anything reaches the model (12 kinds: passwords, keys, tokens, private keys,
  card numbers and more), never records what is typed at a password prompt, keeps only the last 200 lines in memory,
  and has no off switch for the hiding. Every command it suggests is a card you run yourself; a fix is typed into the
  prompt and never run. The terminal's settings are locked like the others.
- **The right-now note** (which app is in front, what else is open) passes window titles through the injection guard
  and marks them as page text. Password managers, password boxes and private browser windows are never named.
  Titles can be left out in Settings > Privacy.
- **Lessons the AI learns** wait for your OK before they are kept; a lesson can't loosen a setting, a permission or a
  card.
- **New settings are human-only**: plan first, window titles in the note, task window size, Finding notes, Close
  finished tasks after, the terminal's settings. The guard stops any tool call or hidden order that tries to change them.

## Still open

- **Same-account programs outside the sandbox.** A program that runs as `aios` outside the sandbox (an app you opened)
  could read the desk's key file. The program check closes this on a real computer; it was not tested on one yet.
- **The MCP server program pin** (the hash of the server's program) is still in `connections.json`, not the locked
  store. MCP servers run in the sandbox.
- **The "Kept from before" list** is in the service's own data. It only lists old grants for you to keep; keeping them
  still asks for the password.
- **The mail add-on is turned on by you**, in Thunderbird. Svareon does not lower Thunderbird's add-on guard for this.
- **Not tested end to end here:** the real polkit box, pkexec helpers, the first-password screen's save on a real disk,
  bubblewrap with AppArmor after snapd, the desk program check. They are on [MAC-CHECKS-v0.8](MAC-CHECKS-v0.8.md).
