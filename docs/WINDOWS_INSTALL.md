# One-click install for Windows (parked)

Status: an idea for later, written 2026-12-20. Nothing here is built. Check the prices,
rules and links again before starting.

**Goal:** people without developer tools can install satlapse and open it from the Start
menu. No Python, git or terminal.

## Recommendation: a free Microsoft Store app

The main obstacle is that Windows blocks or warns about programs it does not recognise.
Smart App Control checks every program file and DLL that loads, and most of the DLLs in
our Python packages are unsigned.

| Option | Cost | Verdict |
|---|---|---|
| Microsoft Store (MSIX) | Free; Microsoft signs the package | Recommended |
| GitHub download signed by SignPath Foundation | Free for open source | Possible later: the app must already be released and have some reputation. SignPath is shown as the publisher. |
| OV certificate | $150–300 a year | New downloads still show warnings at first |
| Azure Artifact Signing | About $10 a month | Individuals only in the USA and Canada |
| Unsigned installer | Free | Warnings, or blocked outright |

## Steps

1. **Make it behave like a normal app**
   - Its own window, for example Edge in app mode, so MP4 export keeps working. Fall back
     to the default browser.
   - It closes fully when the window is closed, but never in the middle of a job.
   - Opening it twice shows the same window. It finds a free port, and keeps using that
     port, because the browser stores settings per port.
   - Data goes in a `satlapse` folder in the user's folder. The installed program's folder
     is read-only, and Windows may redirect AppData and delete it on uninstall.
   - The app can open that folder and clear old downloads.
   - A log file, and problems explained in plain language.
   - Running from source keeps working as it does now, with `./data`.
2. **Build the package** with a script and GitHub Actions: signed Python from python.org
   plus the packages pinned in `uv.lock`. To prove first: the Store entry can start
   `pythonw.exe` directly, so we need no unsigned launcher of our own. Measure the size;
   expect 100 MB or more.
3. **Private Store test** on a PC with Smart App Control on, and on one without developer
   tools.
4. **Go public:** Store listing, a short privacy page, and a Store button in the README.

## Needed from the project owner

- A Store developer account (free; personal Microsoft account, ID and a selfie). Microsoft
  says nearly 200 markets are covered; check the country first.
- Approval before anything is submitted or pushed.

## Open questions and risks

- **Publisher name:** individual accounts publish "under your own name". Check whether the
  public name can be the project's GitHub name before submitting.
- **Smart App Control:** the Store version should pass, but no source confirmed it. Step 3
  tests it.
- **Licences:** the package would contain the libraries that are now downloaded separately,
  including LGPL ones (GEOS, libiconv). Include all notices and keep those DLLs separate
  and replaceable; see [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md). Never bundle
  FFmpeg.
- **Place search:** Nominatim allows one request per second. Many users may need another
  service.

## Sources

- [Code signing options](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options)
- [Store accounts for individuals](https://learn.microsoft.com/en-us/windows/apps/publish/whats-new-individual-developer)
- [SignPath Foundation terms](https://signpath.org/terms)
- [How Smart App Control decides](https://textslashplain.com/2026/04/28/smart-app-control/)
- [How packaged desktop apps store files](https://learn.microsoft.com/en-us/windows/msix/desktop/desktop-to-uwp-behind-the-scenes)
