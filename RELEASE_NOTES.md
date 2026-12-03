# Release notes

Newest first. Each entry lists what was added or changed, and under
**Fixed** the issues that were resolved. Add new entries at the top, and
append every fix to the running list at the bottom.

## 2026-12-03

### Fixed
- Reader sometimes opened without any styling: a bare title, huge grey
  buttons and no sidebar. The browser had kept the last stream you opened
  in the sidebar as just the stream, without the rest of the page, and
  showed that when the app was opened again. Pages now tell the browser
  to keep the two apart. If it still happens once after this update,
  reload; it shouldn't come back. (`f314fb9`)
- In magazine and card view, clicking a story sometimes opened the article
  part way down instead of at the top. It kept the scroll position of the
  last article you had scrolled down in and closed. (`07ae458`)

## 2026-11-29

### Added
- Save to Links: send a post to Links, your bookmark site, with `b` or
  "Save to Links" under the post, in every view (in card and magazine
  view, from the reading panel). Links suggests a summary and tags; you
  can edit both before saving. Tags that already exist on Links look
  different from new ones, and typing a tag autocompletes from Links.
  Saved posts show "In Links", and opening one again shows it as it is
  on Links, to edit. Reader talks to Links from the server, with an API
  token the browser never sees. Set `LINKS_URL` and `LINKS_API_TOKEN` in
  `.env` (see the README); without them nothing changes. (`d5983d7`,
  `a7fbe01`)
- Save to Links: removing a tag in the dialog now removes it on Links too
  (Reader tells Links to replace the tags instead of merging them). Saving
  waits up to 60 seconds for Links; if it still times out, the message says
  it may have been saved, and opening the post again checks. A post filled
  in from a link already on Links is labelled "As saved on Links", with any
  extra suggested tags still one click away. Tag suggestions load faster,
  and work with older Links versions too. (`c04c5a9`)
- `READER_DB_PATH` sets where the database file lives; unset, it stays
  `db.sqlite3` in the project folder (see the README). (`8ffdb2c`)

## 2026-11-27

### Added
- After 10 failed sign-ins from one address within 15 minutes, that address
  has to wait before it can try again. The password isn't even checked in
  the meantime. This covers the reader's and the admin's sign-in page, and
  counts per address, so nobody can lock you out of your own account from
  elsewhere. (`bb8976f`)
- `READER_ALLOW_PRIVATE_ADDRESSES`, for subscribing to feeds on your own
  network (see below). (`bb8976f`)

### Fixed
- htmx is now served by Reader itself instead of unpkg.com, and the
  Content-Security-Policy allows scripts only from Reader's own address.
  Before, it allowed any script on unpkg, so a feed that got HTML past the
  sanitizer could have loaded one. (`a8122b2`)
- The server fetches only from public internet addresses. Before, a feed, a
  redirect or an icon link could make it fetch from the server itself, its
  network, or the cloud provider's metadata service. (`bb8976f`)

## 2026-11-16

### Changed
- Posts without a title (journals, microblogs) in the expanded view no
  longer repeat the full date on each post. A heading names the day once,
  and each post below it is headed by its time alone, with star and read
  only at its foot (these posts are short). The day heading
  comes back after a titled post from another feed, carries on across
  pages as they load, and moves to the next post when the first one is
  dismissed.

### Fixed
- On a phone, "Keep reading here" in the banner that offers to open a
  summary-only feed's articles on its site ran off the right edge. The two
  buttons now go on two lines when they don't fit side by side.

## 2026-11-13

### Added
- Reader installs as an app on Android: Chrome's "Install" works, and the
  app opens full screen with the orange feed icon. When the server can't be
  reached, the installed app says so and offers "Try again" instead of a
  browser error. `tools/make_icons.py` draws the PNG icons from the same
  shapes as `static/img/icon.svg`. (issue #2)

### Fixed
- Chrome on Android said "This app cannot be installed": the site had no web
  app manifest. (issue #2)

## 2026-11-12

### Changed
- "Mark all as read" (shift+a, or the button) while showing only new items
  now goes on to the next feed with new items, or for a folder the next
  folder with new items, wrapping around in sidebar order. In "All items"
  mode, or when nothing else is new, it stays put as before. (`065ea08`,
  issue #1)
- Shift+a on a feed or folder that has no new items left goes on to the
  next one with new items too, instead of saying "Nothing to mark."

## 2026-11-10

### Added
- `manage.py upgrade_https` (one-off, with `--dry-run`): switches http://
  subscriptions to https:// when the https address serves the feed, for
  feeds that came from an old OPML file. Items and read state are kept.
- Mobile: a "Mark all as read" button under "You've reached the end."
  (`4d46ac0`)

### Changed
- Items without a title: list view shows the first line of the content as
  the title, card and magazine views show just the content (no
  "(untitled)"), and the open article uses its date and time as the title.

### Fixed
- The same article appearing several times when it is in more than one feed
  (for example BBC section feeds). A new item is skipped if another feed
  already has an item with the same URL. Existing duplicates are not
  removed. (`6451d6c`)

## 2026-11-09

### Added
- Manage page: row checkboxes with shift-click range select, and a floating
  bar to refresh or unsubscribe the selection. (`5c1dbcd`)
- `manage.py prune_opml`: checks every feed in an OPML file and writes a
  pruned copy plus a CSV report, without touching the original. (`5c1dbcd`)
- Art-deco patterns and tints as backdrops for magazine posts without a
  picture, stable per post. (`fb681e4`)

### Changed
- Toolbar: "Mark all as read" moved to the right-hand group. (`7ad2168`)
- Backdrop patterns drawn larger, with thinner lines and lower contrast.
  (`7ad2168`)

### Fixed
- Switching between "new" and "all" could hit "Mark all as read" by accident.
  (`7ad2168`)
- Quotes on picture-less magazine posts were hard to read over the busy
  backdrop. (`7ad2168`)

## 2026-11-08

### Added
- First release: a self-hosted, Google Reader-style feed reader (Django,
  SQLite, htmx) with folders and unread counts, expanded and list views,
  stars, search, keyboard shortcuts, feed discovery, favicons, podcast
  enclosures, parallel polling with conditional requests and backoff, 30-day
  auto-read, pruning of old items, OPML import/export, sanitised HTML with a
  strict CSP, and a VPS deployment runbook. (`55e772f`)
- MIT license. (`b0c7191`)
- Automatic deploy to the VPS on every push to `main`, after tests pass.
  (`298bc05`)
- Card view. (`41b9b34`)
- Deploy-setup script for PowerShell, and SSH config aliases in the setup
  scripts. (`b337b6e`)
- Drag and drop feeds into folders in the sidebar. (`befe022`)
- Magazine view, in-app dialogs in place of browser alerts, and
  portrait-aware pictures. (`fc70ef4`)
- Per-feed "Open articles on the site" for feeds that only send summaries.
  (`f574544`)
- Explorer-style sidebar. (`43c4655`)
- Clear message when a site's bot protection blocks the reader. (`76bd0a3`)
- "Disregard" (eye) button to mark a post read without opening it.
  (`0ca5469`)

### Fixed
- Bot-protection blocks showed only as a bare "HTTP 403". (`76bd0a3`)
- Items opened on their site stayed in the "new" list. They now count as
  read, including middle-clicks, and leave the list. (`43c4655`)
- The star on magazine cards could not be reached on phones. (`0ca5469`)
- A starred post's yellow styling bled into the new read button. (`0ca5469`)
- Dropping a feed could leave drag state stuck after a sidebar refresh.
  (`befe022`)
- The PowerShell setup failed against current OpenSSH ("unsupported KEX
  method") and the window closed before the output could be read.
  (`b337b6e`)

---

## Running list of issues fixed

| Date | Issue | Commit |
| --- | --- | --- |
| 2026-11-08 | Setup script window closed before output could be read; bundled `ssh-keyscan` failed on current OpenSSH | `b337b6e` |
| 2026-11-08 | Drag state stuck after a sidebar refresh during a drag | `befe022` |
| 2026-11-08 | Bot-protection blocks reported as a bare "HTTP 403" | `76bd0a3` |
| 2026-11-08 | Items opened on their site stayed in the "new" list; middle-clicks not counted as read | `43c4655` |
| 2026-11-08 | Magazine star unreachable on phones | `0ca5469` |
| 2026-11-08 | Starred styling bled into the read button | `0ca5469` |
| 2026-11-09 | "Mark all as read" could be hit by accident when switching new/all | `7ad2168` |
| 2026-11-09 | Magazine quotes hard to read over backdrop patterns | `7ad2168` |
| 2026-11-10 | Same article repeated when present in several feeds | `6451d6c` |
| 2026-11-16 | "Keep reading here" ran off the edge of the open-on-site banner on phones | `820fea1` |
| 2026-11-27 | Content-Security-Policy allowed scripts from all of unpkg.com | `a8122b2` |
| 2026-11-27 | Feeds, redirects and icon links could make the server fetch from itself, its network or the metadata service | `bb8976f` |
| 2026-11-27 | No limit on password guesses at the sign-in pages | `bb8976f` |
| 2026-12-03 | Articles in magazine and card view sometimes opened scrolled down, where the previous one was left | `07ae458` |
| 2026-12-03 | App sometimes started without its styling (a cached stream pane shown as the page) | `f314fb9` |
