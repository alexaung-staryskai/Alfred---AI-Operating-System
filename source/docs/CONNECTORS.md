# Connecting Google, Microsoft 365 and Zoom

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

## Google Workspace (Gmail, Calendar, Drive)

1. Open Google Cloud Console, create a project, and turn on the Gmail API,
   Google Calendar API and Google Drive API.
2. Set up the OAuth consent screen as "External", in testing mode, and add your
   own Google address as a test user.
3. Under Credentials, create an OAuth client ID of type **Web application** and
   add the Google redirect address above.
4. Copy the client ID and client secret into Settings > Privacy and connectors > Google,
   press Save, then Connect. Sign in on the page that opens in Firefox.

Scopes asked for: `gmail.readonly`, `calendar.readonly`, `drive.readonly`.
With "Allow sending mail" on, also `gmail.send`; with "Allow answering invites"
on, also `calendar.events`. Google marks Gmail access as a restricted scope.
Until your Google app is verified by Google, only the test users you list in
its consent screen can allow it. That is fine for your own testing account, but
publishing an app with it to other people needs Google's security assessment.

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
