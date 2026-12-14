# Connecting Google, Microsoft 365, Zoom and git

Agent-OS talks to these services straight from your computer. There is no
Agent-OS server in between, so each service needs an "app registration"
that belongs to you. You make it once, paste its client ID (and for Google and
Zoom, its secret) into **Settings > Privacy and connectors**, and press **Connect**.

A connector **reads** after you sign in. The AI still asks on a card before it
reads your mail, calendar, files or meetings in a task.

Sending mail and answering invites are **off** until you switch them on, for
each connector, in Settings > Privacy and connectors ("Allow sending mail",
"Allow answering invites"). After you switch one on, press **Connect again** so
the service asks you for that extra permission. Even then nothing is sent until
you press Send on the mail's card (with 10 seconds to undo), and an invite is
answered only when you press Accept, Decline or Maybe on its card. Zoom only
reads. The sign-in token is kept in
a `secrets` folder only your user can open (`~/.local/share/aios/secrets/`, or
on the data disk when you have one).

The redirect address for each service is shown under its row in Settings:

| Service | Redirect address |
|---|---|
| Google | `http://127.0.0.1:7700/oauth/google` |
| Microsoft 365 | `http://127.0.0.1:7700/oauth/microsoft` |
| Zoom | `http://127.0.0.1:7700/oauth/zoom` |

## Google Workspace (Gmail, Calendar, Drive, Docs, Sheets, Slides, Contacts)

In v0.6 Google has its own page: **Tools and connections > Google Workspace**. Pick
what the AI can use, press **Connect with Google**, sign in on Google's own page in
Firefox and press Allow. The key comes back by itself. Agent-OS never sees your
password.

**Preview.** Signing in with one press needs an Agent-OS Google app (a client ID).
This build doesn't have one, because Google has to verify the app first. Until it
is verified, Google lets at most 100 test users allow it. In the meantime, add your
own client ID:

1. Open Google Cloud Console, create a project, and turn on the Gmail, Calendar,
   Drive, Docs, Sheets, Slides and People APIs (switch on only the ones you'll use).
2. Set up the OAuth consent screen. For a company Google Workspace, choose
   **Internal**: only your company's accounts can use it and Google doesn't need to
   verify it. For a personal account, choose **External** in testing mode and add
   your own Google address as a test user.
3. Under Credentials, create an OAuth client ID of type **Desktop app** (or **Web
   application** with the Google redirect address above).
4. Press **Add a client ID…** on the Google Workspace page and paste the client ID
   and client secret.

What the AI can do, per service (the defaults are in bold):

| Service | Levels | Scopes asked for |
|---|---|---|
| Gmail | **Read, draft** / Read only / Off | `gmail.readonly` and `gmail.compose`; Read only asks for `gmail.readonly` alone |
| Calendar | **Read only** / Ask to edit / Off | `calendar.readonly`; Ask to edit adds `calendar.events` |
| Drive | **Read only** / Off | `drive.readonly` |
| Docs | **Read only** / Ask to edit / Off | `documents.readonly`; Ask to edit adds `documents` |
| Sheets | **Read only** / Ask to edit / Off | `spreadsheets.readonly`; Ask to edit adds `spreadsheets` |
| Slides | **Read only** / Off | `presentations.readonly` |
| Contacts | **Read only** / Ask to edit / Off | `contacts.readonly`; Ask to edit adds `contacts` |

Things to know:

- **Sending mail:** Google's `gmail.compose` scope also allows sending, so Google's
  consent page says that email can be sent. Agent-OS still shows you every email on a
  card and sends only when you press OK, one email at a time. To keep sending out of
  reach at Google's end too, set Gmail to Read only.
- **Edits:** each edit shows a card first. For Sheets, the card names the file, its
  owner and when it last changed, the range, how many filled cells it overwrites, and
  each old and new value. Values go in as plain values. Undo in the action log puts a
  sheet back if nobody changed those cells since.
- **Accounts and keys:** one Google account at a time. The key is kept in a private
  file on the computer that only the user can read. It is not encrypted, so use
  full-disk encryption on laptops. Disconnect deletes the key and asks Google to take
  back its access. You can also remove access yourself at
  myaccount.google.com/permissions.
- **Cloud models:** with a cloud model switched on, what the AI reads from Google
  is sent to that provider.

## Code and git (GitHub, GitLab, your own server)

**Tools and connections > Code and git** connects one GitHub account, one GitLab
account or your own git server. The AI sees only the repositories you pick. It may
read and clone them. Making a branch (always named `ai/…`), pushing to it, opening a
pull or merge request, commenting and running a workflow each show a card first.
Pushing to main asks first, and nothing is ever deleted.

Give it the smallest token that works:

- **GitHub:** a fine-grained personal access token for only the repositories you
  picked, with Contents (read and write), Pull requests (read and write), Issues
  (read and write) and Actions (read and write, only if you want it to run
  workflows). Don't use a classic token.
- **GitLab:** a personal or project access token with `api` and `write_repository`.
  Use a project access token to limit it to one project.
- **Your own server:** a new SSH key made just for the AI (the page shows the public
  half to add on the server), or an access token or app password.

A push is refused if the copy's git settings point somewhere else (`pushurl`, an
extra HTTP header), if the copy changed while the card was open, or if the folder's
remote isn't the repository you picked. Changes to CI files (`.github/workflows`,
`.gitlab-ci.yml`) are named on the card. Revoke a token on the service's own
settings page, then press Disconnect.

## Microsoft 365 (Outlook mail, Calendar, OneDrive)

1. In the Microsoft Entra admin center, go to App registrations > New
   registration. Pick "Accounts in any organizational directory and personal
   Microsoft accounts".
2. Add a platform of type **Mobile and desktop applications** with the
   Microsoft redirect address above. No secret is needed, because sign-in uses
   PKCE.
3. Copy the Application (client) ID into Settings > Privacy and connectors > Microsoft 365,
   press Save, then Connect.

Scopes asked for: `Mail.Read`, `Calendars.Read`, `Files.Read`, `User.Read`,
`offline_access`. With "Allow sending mail" on, also `Mail.Send`; with "Allow
answering invites" on, also `Calendars.ReadWrite`. A work account may need its
admin to approve these first.

## Zoom (upcoming meetings, recordings)

1. In the Zoom App Marketplace, choose Develop > Build App > General App
   (user-managed).
2. Add the Zoom redirect address above as the OAuth redirect URL and to the
   allow list.
3. Add the read scopes for meetings and recordings.
4. Copy the client ID and secret into Settings > Privacy and connectors > Zoom, press Save,
   then Connect.

## Calendar sync

Once Google or Microsoft 365 is connected, the Calendar page's **Sync** button
copies your events into the local calendar. Sync only reads: events you add on
this computer are not sent back.

## What has been tested

The sign-in flow, token storage, the AI's read tools, sending a mail after Send
(and holding it back on Undo or Stop) and answering invites were tested against
a stand-in service. They have not yet been tried against the real Google,
Microsoft or Zoom servers.

In v0.6, the Google Workspace levels, the Sheets card and its Undo, and the git
push checks were tested against stand-in Google and git services (`v05_test`,
`gitconn_test`), not yet against the real Google, GitHub or GitLab.
