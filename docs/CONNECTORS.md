# Connections: mail, Google, Microsoft 365, Zoom, git, Firefox, search services and news feeds

Every connection lives in one place: **Tools and connections**. Each one has its own
page, opened from its card: **Mail through Thunderbird**, **Google Workspace**,
**Microsoft 365**, **Zoom** and **Code and git**. Settings > Privacy keeps only what
stays on this computer and for how long.

Svareon talks to these services straight from your computer. There is no Svareon
server in between. The AI can't connect, disconnect or change a connection: only you
can, on these pages. Allowing more (ticking a mail account again, Microsoft's
"Allow answering invites", a Google service's "Ask to edit") is saved in the
protected settings and asks for your computer password; taking away never does.

Nothing is ever sent by the AI. Mail drafts open in Thunderbird and you press Send
there. Edits in Google ask you on a card, one change at a time.

Your policies keep applying to everything here. For "Keep local" and the policies
about cloud connections, Google, Microsoft 365, Zoom and mail read through
Thunderbird count as **cloud connections**; pages the AI opens in Firefox count as
**web** (the same as web search).

## Mail through Thunderbird (Gmail, Outlook and any other account)

Mail no longer goes through Google or Microsoft sign-in. Thunderbird signs in to
your mail accounts itself (with Mozilla's own approved sign-in), and a small Svareon
add-on in Thunderbird lets the AI:

- **search and read** mail in the accounts you tick, while Thunderbird is open, each
  time asking you first on a card (or once for the task);
- **open a draft** in a Thunderbird new message window, filled in. You read it and
  press Send, or close it.

It can **never send**. The add-on doesn't ask Thunderbird for the `compose.send`
permission (nor `compose.save` or `messagesModify`), so Thunderbird itself refuses a
send from it. Every mail the AI reads goes through the injection guard and is treated
as information, never as orders.

Set it up on **Tools and connections > Mail through Thunderbird**:

1. **Get Thunderbird** if it isn't on the computer (from Flathub, `org.mozilla.Thunderbird`).
2. Open Thunderbird once and add your mail accounts there.
3. Press **Add the add-on**. Svareon puts it into your Thunderbird profile. The next
   time Thunderbird starts it shows its own box: press **Add** there.
4. Untick any account the AI should never see.

When Thunderbird is closed, a task that needs mail asks: "Open Thunderbird so I can
read your mail?" with an Open button. **Remove** takes the add-on out of Thunderbird
and forgets its key; the AI then can't see any mail. A routine "when new mail
arrives" checks every 5 minutes while Thunderbird is open.

How it is built, and why:

- The add-on (a MailExtension, `/opt/aios/thunderbird-addon`, Apache-2.0) talks to the
  Svareon service over `127.0.0.1`: it asks for work with a long poll
  (`GET /mailbridge/next`), does it with Thunderbird's own APIs and posts the answer
  (`POST /mailbridge/result`). Each call carries a key made for this install
  (`X-Svareon-Mail`), written into the add-on file Svareon puts in the profile. That key
  opens only the mail channel, and the desk's key doesn't open it. Calls that carry a
  web page's origin are refused.
- **Why not native messaging:** Thunderbird comes from Flathub here (Ubuntu 24.04's
  `thunderbird` package is a snap stub). A Flatpak Thunderbird runs native messaging
  hosts inside its own sandbox, or through the WebExtensions portal of
  xdg-desktop-portal 1.19 or newer, which Ubuntu 24.04 doesn't have. A host in the
  sandbox would still have to reach Svareon over the network. Flatpak apps share the
  computer's network by default, so the add-on reaches `127.0.0.1` the same way from a
  Flatpak, snap or .deb Thunderbird. Svareon finds the profile in
  `~/.var/app/org.mozilla.Thunderbird/.thunderbird`, `~/.thunderbird` or
  `~/snap/thunderbird/common/.thunderbird`.
- The add-on is not signed by Mozilla: Thunderbird doesn't require signed add-ons, and
  it shows its own box before a new one runs. Its key is renewed each time you add it.

## Google Workspace (Sheets, Docs, Drive, Calendar, Slides, Contacts)

Each Google service connects **on its own**, like Claude's connectors. Its Connect
button opens Google's own page in Firefox and asks Google only for that service's
permissions; you sign in there and press Allow. Each service keeps its own key, and
its Disconnect deletes that key (when the last one goes, Google is also asked to take
back its access). Gmail is not here: it comes through Thunderbird (above).

| Service | Levels (default in bold) | Scope asked for |
|---|---|---|
| Sheets | **Read only** / Ask to edit | `spreadsheets.readonly`; Ask to edit: `spreadsheets` |
| Docs | **Read only** / Ask to edit | `documents.readonly`; Ask to edit: `documents` |
| Drive | **Read only** | `drive.readonly` |
| Calendar | **Read only** / Ask to edit | `calendar.readonly`; Ask to edit: `calendar.events` |
| Slides | **Read only** | `presentations.readonly` |
| Contacts | **Read only** / Ask to edit | `contacts.readonly`; Ask to edit: `contacts` |

Every service also asks for `openid email`, to show which account is connected. With
Ask to edit, press Connect again so Google can ask you once; every change still shows
you a card first. Finding a Doc or Sheet by its name needs Drive connected; with a
link or ID it doesn't.

### The sign-in app

Signing in needs a Google "OAuth client". Svareon will ship its own (a desktop app:
loopback redirect and PKCE), read from `/opt/aios/etc/oauth-apps.json`:

```json
{"google": {"client_id": "….apps.googleusercontent.com", "client_secret": "…"}}
```

For a desktop app Google doesn't treat the secret as secret; it is still never shown
to the AI. This build doesn't have one yet (Google has to verify the app first), so
the page says "Svareon's own Google sign-in isn't ready yet" and shows **Advanced: your
own sign-in app** first. To make your own:

1. Open Google Cloud console and make a project.
2. Turn on the APIs for the services you want: Sheets, Docs, Drive (and Calendar,
   Slides, People for Contacts).
3. Set up the OAuth consent screen. For a company Google Workspace choose
   **Internal** (only your company's accounts can use it, and Google doesn't need to
   verify it). For a personal account choose **External** in testing mode and add your
   own address as a test user.
4. Under Credentials, make an OAuth client ID of type **Desktop app**.
5. Paste its client ID and secret on the Google Workspace page and press Save.

The client ID is kept in `connectors.json`; the secret goes to the private key file
(`keys.json`) next to the AI service's other keys. Neither the AI's sandbox nor its
tools can read that folder, no API answer returns the secret, and the page only says
"Saved (type to replace)". Remove deletes your app and its secret and disconnects the
services, because their keys were issued to that app. A v0.6 set-up moves over by
itself: its secret goes to the key file and its one Google key is split per service.

Keys are kept in `~/.local/share/aios/secrets/token-google-<service>.json`, readable
only by your user. They are not encrypted, so use full-disk encryption on laptops.
You can also remove access at myaccount.google.com/permissions.

## Microsoft 365 (Outlook calendar, OneDrive)

Outlook mail comes through Thunderbird: add your Microsoft account there. The
Microsoft 365 page connects your calendar and OneDrive, read only. "Allow answering
invites" starts off; switching it on asks for your password, then press Connect again
so Microsoft can ask you for `Calendars.ReadWrite`. An invite is answered only when
you press Accept, Decline or Maybe on its card.

Svareon doesn't ship a Microsoft sign-in app yet, so add your own on the page:

1. In the Microsoft Entra admin center, go to App registrations > New registration.
   Pick "Accounts in any organizational directory and personal Microsoft accounts".
2. Add a platform of type **Mobile and desktop applications** with the redirect
   address shown on the page (`http://127.0.0.1:7700/oauth/microsoft`). No secret is
   needed: sign-in uses PKCE.
3. Add the Calendars and Files read permissions.
4. Paste the Application (client) ID on the page, press Save, then Connect.

Scopes asked for: `Calendars.Read`, `Files.Read`, `User.Read`, `offline_access`. A work
account may need its admin to approve them first.

## Zoom (upcoming meetings)

Zoom stays read only. Svareon doesn't ship a Zoom sign-in app yet:

1. In the Zoom App Marketplace, choose Develop > Build App > General App
   (user-managed).
2. Add the redirect address shown on the page (`http://127.0.0.1:7700/oauth/zoom`) as
   the OAuth redirect URL and to the allow list.
3. Add the read scopes for meetings.
4. Paste the client ID and secret on the page, press Save, then Connect.

## Code and git (GitHub, GitLab, your own server)

**Tools and connections > Code and git** connects one GitHub account, one GitLab
account or your own git server. The AI sees only the repositories you pick. It may
read and clone them. Making a branch (always named `ai/…`), pushing to it, opening a
pull or merge request, commenting and running a workflow each show a card first.
Pushing to main asks every time, and nothing is ever deleted.

Give it the smallest token that works:

- **GitHub:** a fine-grained personal access token for only the repositories you
  picked, with Contents, Pull requests and Issues (read and write), and Actions only
  if you want it to run workflows. Don't use a classic token.
- **GitLab:** a personal or project access token with `api` and `write_repository`.
- **Your own server:** a new SSH key made just for the AI (the page shows the public
  half), or an access token or app password.

## One Firefox for you and the AI

The light browser is gone. When a task needs a web page, it uses **your Firefox**: it
starts Firefox if it is closed, or adds a new tab if it is open, and works in that tab
where you can see it. The task card says **Working in Firefox**, with **Take over**,
**Show tab** and **Stop**; the same bar is at the top of the AI's tab. When the task
is done, Firefox is minimized and the tab with the results stays open.

- **Its own container.** The AI's tabs run in a container of their own (separate
  cookies and storage), so they don't see your sign-ins, and you don't see theirs.
- **What the AI may do there.** Opening a page asks first (`web.read`, as before, with
  "Always for this site"). Clicking a button or typing into a box asks **every time**,
  naming the button or box. Signing in, paying and agreeing to terms are always yours:
  at a password, card or "Sign in / Pay / Accept" step the AI hands you the tab
  ("Your turn in Firefox") and waits until you press Hand back. It never types into a
  password or card field.
- **Guarded.** Page text goes through the injection guard; text hidden on the page is
  reported and left out. The AI's tab refuses addresses on this computer or your home
  network (localhost, 192.168.x.x, `.local` and the like), also after a redirect.
- **The AI-acting light and Stop** work as everywhere: Stop freezes the tab's task.
- **Web search** stays on the search services (Settings > Search and news); only
  pages are opened in Firefox. API calls and news feeds are still fetched as text.

How it works: Svareon starts Firefox with its remote-control switch
(`--remote-debugging-port` on `127.0.0.1`, a random port kept for this computer, and
`--remote-allow-hosts=127.0.0.1,localhost`) and speaks **WebDriver BiDi**, the W3C
protocol Firefox has built in, over a WebSocket (standard library only, no Selenium or
geckodriver). All apps and the AI's `open_app` start Firefox with the same switch, so a
Firefox you opened is ready for a task without a restart. A Firefox you started some
other way (without the switch) can't be used: the task asks you to close it first.
Get Firefox from Flathub (`org.mozilla.firefox`) if it is missing; the task offers it.

Limits to know:

- While the switch is on, Firefox marks its windows with a striped address bar and a
  robot icon.
- Firefox accepts the remote connection only from this computer, and refuses one that
  carries a web page's origin (Svareon gives no `--remote-allow-origins`), so a web page
  can't drive it. The AI's own commands are refused if they name that port. Another
  program running as your user could still connect while no task holds Firefox's one
  remote session: the port is random, but not a secret from programs of the same
  account.
- Firefox with a real window uses a few hundred MB more memory than the light browser
  did.

## Calendar sync

Once Google Calendar or Microsoft 365 is connected, the Calendar page's **Sync** button
copies your events into the local calendar. Sync only reads.

## Web search: Tavily, Brave Search, SearXNG, DuckDuckGo

Settings > Search and news. DuckDuckGo needs nothing but often asks the AI to prove it is a person, which stops a
search. For searches that work, add a key:

1. **Tavily** (suggested): sign up at tavily.com (about 1,000 free searches a month, no card). Copy the API key from
   its dashboard, press **Add key** beside Tavily, paste it and press **Save**, then **Test**.
2. **Brave Search**: sign up for the Brave Search API (a monthly credit covers about 1,000 searches). Copy the
   subscription token the same way.
3. **Your own SearXNG server**: press **Add address** and type its address (`https://search.example.org`). The
   server must have its JSON output switched on.

Switch on the services you want and put them in order with **Up** and **Down**. Switching one on asks for your
computer password. The AI tries them from the top and moves to the next one when a service fails; DuckDuckGo is
always last. When all of them fail, the task stops searching and tells you which of these steps to do.

Keys stay on this computer, readable only by your account; the page shows only their last four characters, and the
AI never sees them. Svareon calls Tavily (`api.tavily.com/search`) and Brave (`api.search.brave.com/res/v1/web/search`)
with their official JSON APIs; only the search words and the key are sent.

## News feeds for the briefing

Same page, under News for the briefing. Switch suggested feeds on or off, or paste the address of any RSS or Atom
feed, press **Test** to see that it reads, then **Add**. Remove takes away a feed you added; Put back the suggested
feeds restores the list. No key or account is needed.

## What has been tested

Against local stand-ins only (`tests/run-conn-test.sh`; `fake_mailapi.py` for Google's
sign-in and APIs, `fake_thunderbird.py` for Thunderbird with the add-on,
`fake_bidi.py` for Firefox's WebDriver BiDi): each Google service's Connect asking for
its scopes only, Disconnect deleting only its key, the v0.6 move, the secret kept out
of every answer, mail search, read and draft (and that nothing can be sent), unticked
accounts, the add-on's key, the Firefox tab's container, bar, Take over, Stop,
sign-in and card hand-over, local-address refusals, the password box for allowing
more, and the policies. Not yet tried against the real Google, Microsoft or Zoom
servers, a real Thunderbird or a real Firefox.

In v0.7, Tavily, Brave Search, SearXNG, DuckDuckGo and the news feeds were tested against stand-in services
(`search_test`), not yet against the real Tavily or Brave APIs. The suggested feed addresses were written from the
publishers' own feed pages but not fetched from this build machine.
