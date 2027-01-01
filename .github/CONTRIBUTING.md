# Contributing

Bug reports and ideas are welcome: open an issue. Never include real health information, tokens or keys; the
simulator's synthetic patients are the easiest way to show a problem. Security problems go through
[SECURITY.md](SECURITY.md), not a public issue. Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

## Code contributions

Syntropy Health is open source under the [GNU Affero General Public License v3.0 only](../LICENSE). Every contributor
signs the [Contributor License Agreement](CLA.md) once. It lets Syntropy Labs license your contributions under the AGPL
and under other terms, such as for the parts of Syntropy Health that aren't open source, and you keep the copyright to
your work.

1. Open an issue before starting on a pull request, so we can agree on the change.
2. Read the [CLA](CLA.md), then sign it by posting this comment on your pull request:

   > I have read the CLA Document and I hereby sign the CLA

   If you contribute as part of your job, your employer needs to sign a corporate agreement first
   (contact@syntropylabs.io).

Pull requests from contributors who haven't signed can't be merged.

## Getting set up

```bash
git clone https://github.com/EnriqueNeyra/syntropy-health && cd syntropy-health
scripts/run.sh dev   # a local server with auto-reload at http://localhost:8000 (Python 3.12+)
```

Use the built-in EHR simulator and the simulated Oura and WHOOP sources for data; never develop against real records.
A checkout doesn't have the relay key that release builds carry (`scripts/release_key.py`), so it doesn't offer
Syntropy's registrations with health systems, Oura and WHOOP; the simulator and simulated sources don't need them.

## Where things are

```
app/
  main.py            FastAPI app, security headers, startup (migrations, scheduler)
  api/               HTTP routers
  core/              config, SQLite and migrations, encryption, auth, settings
  store/             data access: profiles, records, biometrics, sleep, training, goals, chats
  services/          sync, imports, insights, the assistant and its AI connections
  connectors/        SMART on FHIR client, FHIR normalizer, UCUM units, Oura, WHOOP, Google Health, Apple Health
  simulator/         built-in SMART on FHIR EHR with synthetic patients
  mcp_server.py      MCP server for AI apps
  cli.py             the syntropy-health command
  static/            the web app: ES modules and CSS, no build step
  data/              institution directory, lab catalog
docker/              the Docker image: its Dockerfile, what it starts, and the check CI runs on it (docker-compose.yml stays at the top)
desktop/             Mac and Windows apps
scripts/             installers, directory refresh
cloudflare-worker/   OAuth relay for Oura, WHOOP and Google Health, and where feedback from the app waits (+ tests)
tests/               pytest suite, fully offline
```

See [How it works](https://health.syntropylabs.io/docs/) for how it fits together.

## Before you open a pull request

```bash
scripts/run.sh test               # the whole suite, offline, a few minutes (a process for each core)
scripts/run.sh lint               # ruff
cd cloudflare-worker && npm test   # if you changed the relay worker
```

Changing a dependency? Edit the range in `pyproject.toml`, then run `uv lock` and commit `uv.lock`: it fixes the exact
versions, with their hashes, that releases, the Docker image and CI install, and CI fails if it's out of date.

Changing what's stored? A schema change is a new file in `app/core/migrations` (never an edit to one on main), with its
case added to `tests/test_migrations.py`. Rows that need correcting go through `app/core/data_fixes.py`, and any other long
rewrite through `db.write_in_batches`: both keep the server answering.

The web app has no build step: check your change in the browser in light and dark appearance, and at phone width. The browser tests do the same for every page: `pip install -e ".[checks]"` and `pytest tests/e2e`, with Chrome installed. Set `AXE_CORE_JS` to a copy of axe-core to add the accessibility pass, as CI does, and `E2E_ENGINE=webkit` or `firefox` for Safari's engine or Firefox (`playwright install webkit firefox`).
When a change alters how a page in the README's pictures looks, take them again with `python -m scripts.pictures` and
look at each one before committing it. Its `--website` option takes the website's too.

Add an entry under **Unreleased** in [CHANGELOG.md](../CHANGELOG.md).

## What runs on GitHub

| Workflow | When | What |
|---|---|---|
| CI | pushes to main, pull requests | lint and `uv.lock`'s freshness, an audit of what's locked, the test suite (Python 3.12 and the newest, and on Mac and Windows; a test that fails is run again on its own, and passing then is a warning rather than a failure), the browser tests in Chrome, the relay worker's tests, an upgrade from the last release with every record compared before and after (`scripts/upgrade_trial.py`), the installers on real Linux, Mac and Windows machines, and the Mac and Windows apps (apps.yml). What needs a Mac runs on main only, which a release waits for: GitHub is often short of Macs. Before the owner's pull requests merge, `python -m scripts.mac_tests NUMBER` runs the Mac's tests on their own Mac |
| Docker image | pushes to main, pull requests; started by Release on its tag | builds, runs and scans the image; publishes `:main` from main, and the version for a release (built with nothing from the cache, and arm64 runs first, under emulation). Publishing needs the `SYNTROPY_RELAY_KEY` repository secret |
| Docker image refresh | weekly | rebuilds the latest release's code on today's base image and `uv.lock`, and once its own tests pass with them and it has taken over the data of the image people have, moves `:latest` and `:1.2`, unless a newer release was offered or this one held back meanwhile. `:1.2.3` stays as released. By hand, with `back_to`, it moves `:latest` back to an earlier image of the same release |
| Daily check | each time the daily check runs | nothing: it's how `python -m scripts.upkeep` knows that the daily check, a Claude task in the cloud, still runs, and tells the owner after two days without it |
| Directory refresh | weekly | rebuilds the health-system directory from each vendor's published list and checks every sign-in, then opens a pull request that merges by itself unless a person should look. What's unusual in where people sign in is confirmed with the vendor's list, asked again, and with the address itself (`scripts/confirm_directory.py`), up to Thursday, and only what isn't confirmed waits. The project's GitHub App opens it, with the `ISSUE_APP_CLIENT_ID` variable and the key in the `issue-writer` environment |
| Sign-ins | every day; for each release; when what the app asks a health system for changes | sends the app's own sign-in request to a dozen health systems of each vendor. Nothing is released while a vendor turns it away there. (athenahealth shows its sign-in page first and looks at the request afterwards, so a refusal there isn't seen) |
| Supply chain | weekly | audits `uv.lock`, scans the published image, tries the suite on the newest dependencies, and runs the browser tests in Firefox and in Safari's engine, which the iPhone app and the Mac's window use; anything wrong opens one issue. It can read GitHub's cache and not write to it, like AI tools |
| AI tools | weekly, and pull requests that change how the tools are run | installs the latest Codex CLI and Antigravity CLI on Windows, Mac and Linux and has Ask run them against a stand-in model on the runner (no account, nothing sent out): each tool's own shell, web search and files have to be refused and Syntropy's lookups answered. Not part of "CI passed" |
| Release | a `v*` tag on a commit on main; by hand | builds and checks the Mac and Windows apps (CI on that commit leaves the Mac one to it); on a tag it also waits for CI to pass on that commit on main and publishes the release, on trial. It's a draft until every file is on it, and the files of one that's out are never changed, also when the run is started again (`scripts/publish_release.py`, which also repeats a request that failed). By hand (Actions → Release → Run workflow), it builds them without releasing anything |
| Rollout | every two hours; after a release; by hand | with `AUTO_RELEASE` on, makes the next release when something's waiting for one (`scripts/release.py`). Tries a release's published files on Linux and its apps on a Mac and Windows against the last release's data, and offers it to everyone a day later, `:latest` included. By hand it holds a release back, skips the wait for one of four reasons (`scripts/rollout.py`), or makes the next release without waiting for the two hours |
| Downloads | daily | adds up GitHub's own count of each release's downloads, without our trials, and puts it on the `stats` branch for the website (`scripts/downloads.py`) |
| Tag release | a change to `APP_VERSION` merged into main | tags that version, which starts Release |
| Relay | changes to `cloudflare-worker/` on main; by hand | deploys the relay to Cloudflare once its tests pass, with `APP_FEEDBACK` as it is then |
| Runner retry | a CI, AI tools or Supply chain run that failed; every half hour, for releases and their trials | when the only jobs that didn't pass are ones GitHub never gave a runner (it happens to macOS jobs when its runners are short), runs those again, at most twelve times, which takes about four hours, or seven for a release. A job that ran and failed is left for a person to read |
| CodeQL | pushes to main, pull requests, weekly | security scanning (public repository only) |
| Issues | a new issue, or an answer to a question it asked; by hand | reads it, checks it against the code, labels it and answers, takes down private details, and can fix it as a pull request. Off unless the `ISSUE_AUTOMATION` repository variable says how far to go. See below |
| Issues follow-up | every six hours | reads again an issue Claude couldn't be reached for, and tells whoever reported a fault when its fix is merged and when it's released |
| Feedback | every four hours; by hand | reads what people sent from inside the app, and makes issues of what can be public. Off unless the `APP_FEEDBACK` repository variable is `on`. See below |
| CLA | pull requests | checks that whoever opened it, and everyone with commits in it, has signed the CLA (the maintainer and bots need not, in pull requests they opened) |

Pull requests into main need **CI passed** (every CI job succeeded), **image** and **CLA**.

Dependabot proposes dependency updates weekly (Python, in `uv.lock`, and the Docker base image's digest) and monthly (the
workflows' actions, and the Claude Code that reads issues). uv's own version moves by hand: it's in the Dockerfile, the installers and the workflows, and
`tests/test_deployment_files.py` keeps them the same. So does setuptools, which builds the wheel: `pyproject.toml` names
its version and `.github/build-constraints.txt` its hashes.

### Issues

An issue here is first read by the Issues workflow, so the first reply may be automatic (it says so). `ISSUE_AUTOMATION`, under
Settings → Secrets and variables → Actions → Variables, is how far it goes: `off`, `reply`, `pull-request` or `merge`.
What each does, which files a fix may never touch and every other limit is in `scripts/issues/policy.py`.

- To stop it: `gh variable set ISSUE_AUTOMATION --body off`. To keep it away from one issue, label it `hold`.
- To see what it would do with an issue, without doing it: Actions → Issues → Run workflow, or on your own computer
  `python3 -m scripts.issues.desk try FILE`, with a file like those in `tests/fixtures/issues`.
- Everything in an issue is treated as hostile. What reads it has no tools, no key that writes and no network but Claude's;
  what writes runs no model and nothing a model wrote. A change to any of that needs `tests/test_issue_automation.py` to say
  what it stops.
- A plain fault that isn't fixed there gets the label `look into`: `python -m scripts.upkeep` then gives the daily check a place to
  start (a part of the app, a vendor, an error's name, our own files and functions in them), all from lists in `scripts/issues/lead.py`, and
  never a word of the issue. The fix is the project's own work, on a branch named `issue-NUMBER`, so whoever reported it is told when it's
  out. The issue counts as fixed only if the fix changed one of the functions named there. If it didn't, or none was named, it stays open
  with `needs owner`: read it, and if that was the fault after all, swap that label for `fixed on main`.
  Anything in it that wasn't there when it was read, such as a later comment or an edit, is for the owner to read, and stays on the list
  until they write under it, also once it's fixed. After an edit, have it read again: `gh workflow run issues.yml -f issue=NUMBER -f dry_run=false`.
  One in the phone apps goes to their own daily check, in their repository, where scripts/held.py keeps pairing, keys and how measurements are
  read for the owner. Whoever reported it isn't told by itself: a store has to let the fix out first.
  Faults in signing in to the app, encryption, backups, pairing, updates and Ask, ideas, security, in-app feedback, attempts to steer an AI, and fixes the automation wrote stay the owner's (`needs owner`).
- `private details removed` means that the text is down but still in the issue's history: `gh issue delete NUMBER` removes both.
  A run's log can hold what a model made of an issue, so delete its runs too: `gh run list --workflow issues.yml`, then
  `gh run delete ID` for those named "Issue NUMBER", also with ", edited" after it. The same goes for an issue titled "Moved to a private report".

### Feedback

Settings → About → Send feedback works without a GitHub account. Someone's own server sends what they wrote, with the
version, how it's installed, the system and the browser, to the relay (`cloudflare-worker/feedback.js`). The relay deletes it
within 30 days, and Cloudflare can bring it back for 30 more, so the privacy page says 60 for that copy. The form says what
goes along and links to that page, which says the rest. Every four hours the Feedback workflow has a model with no tools put
it into new words, and code lets through only words that the app's own pages use, without those about anyone's health
(`Plain` in `scripts/issues/feedback.py`). That becomes an issue labelled `app feedback`, which the Issues workflow treats as
any other, with fewer fixes a day, and each of them waits for the owner whatever the level.

In the iPhone app, Send feedback offers an email instead, and the server refuses the form's request from there. Its page in the App
Store says "Data Not Collected", and Apple counts a form in a page the app shows. Keep it so while the page says that.

- **Nobody's own words are ever published:** not in an issue, a run's log, an output or an artifact. What can't be said safely (private
  details, security, medical questions, attempts to steer an AI, words `Plain` doesn't know, or a summary that repeats the message
  rather than rewording it, which `copied` checks) is listed by its reference in one issue, "Feedback from the app, kept private".
  It doesn't say why. The one thing quoted is an error message that the app's own code has.
- To read one: Cloudflare's dashboard → Storage & databases → Durable Objects → `FeedbackBox` → Data Studio, open the object
  named `feedback`, then `SELECT * FROM feedback WHERE ref = 'K7M2P9QX'`. The address for a reply, if one was left, is only there.
- To delete one before its time, which the privacy page lets people ask for by email: in the same place, find it by the day they
  sent it, `SELECT ref, datetime(at / 1000, 'unixepoch') AS sent, words, email FROM feedback ORDER BY at`, and then
  `DELETE FROM feedback WHERE ref = 'K7M2P9QX'`. Never search for their words or address: Cloudflare's audit log keeps each query.
  Cloudflare can still bring it back for 30 days, and Anthropic's copy goes 30 days after it was read. If there's an issue made
  from it, `gh issue delete NUMBER` if they want that gone too.
- Whoever reads it there gives an AI with tools the problem in their own words, never the message: a stranger wrote it.
- To start it, in this order:
  1. The website's privacy page says what happens to feedback, and is live.
  2. **Model improvement is off** for the Claude account whose token is in the `issue-model` environment (claude.ai → Settings →
     Privacy). The privacy page says so. With it on, Anthropic keeps what people wrote for up to five years and trains on it.
  3. `gh variable set APP_FEEDBACK --body on && gh workflow run relay.yml`
  4. A dry run: Actions → Feedback → Run workflow. It reads only what's waiting, and with nothing there it stops after the first
     job and has tried nothing else. So send one from the released app first.
- To stop it: `gh variable set APP_FEEDBACK --body off && gh workflow run relay.yml`. Send feedback then opens the report on GitHub
  instead, and what's still waiting isn't read by the workflow any more, only deleted in its time. If GitHub can't deploy, set
  `FEEDBACK` to `off` among the relay's variables in Cloudflare's dashboard too. That alone doesn't last: the next deploy goes by
  `APP_FEEDBACK`.
- **Don't revert the relay to before feedback, or roll it back in Cloudflare:** once the class that holds feedback is deployed,
  Cloudflare refuses any version without it, and the Oura and WHOOP sign-ins with it. To put the sign-ins back to how they were,
  set `APP_FEEDBACK` to `off`, bring back `worker.js` alone and keep the class, its binding and its migration. `wrangler.toml` has the
  commands. Try them with `npx wrangler deploy --dry-run` in `cloudflare-worker/` before merging.
- To see what it would do with what's waiting, without doing it: Actions → Feedback → Run workflow. Or with a message of your own, on your own computer
  `python3 -m scripts.issues.feedback try FILE`, with a file like those in `tests/fixtures/feedback`.

## The phone apps and the website

They're in private repositories of their own, and make one product with this one: a change isn't finished until all three agree.
People update the server and the phone app at different times, so each has to work with the versions people have of the other.

`tests/fixtures/phone_apps.json` lists the phone apps people have and what each asks of the server, and
`tests/test_phone_apps.py` does all of it as each app, over the real network door. A new version goes on the list when it's sent to
a store, and none can be made to need less (`scripts/phones.py`).

GitHub enforces no checks in those two, so `python -m scripts.land OWNER/REPOSITORY NUMBER` is how to merge there: only what passed.
`python -m scripts.upkeep` with a repository's name lists what's stuck in it, the website being behind a release included.

The maintainer's Mac runs what's on main between releases: `python -m scripts.latest_here follow` builds each commit there that CI
passed and puts it in the installed app's place once its window is closed or the Mac has been idle for half an hour, or takes it back if it doesn't come up. `status` says
where it is, and `stop` goes back to releases.

## Releasing

With the `AUTO_RELEASE` repository variable set to `on`, this happens by itself, at most once a week, when there's something
under **Unreleased**: `scripts/release.py` has everything that stops it. Data at risk, a security fault or something broken for everyone
doesn't wait for the week: release that by hand. `<!-- not yet: why -->` under that heading holds it.

By hand, open a pull request that sets `APP_VERSION` in `app/core/config.py` to the new version and renames the changelog's
**Unreleased** heading to it (`## 1.2.0`). Merging it releases: the version is tagged, and once CI passes on it the Mac
and Windows apps, the Python wheel and the Docker image are built and published, with that changelog section as the
release notes.

It's on trial then: a pre-release, which nothing installs by itself. Rollout tries it as an upgrade, and a day later installers, `syntropy-health update`, the apps' update checks and Docker's `:latest` use it. Both of
these are Actions → Rollout → Run workflow, or:

```sh
gh workflow run rollout.yml -f action=hold -f tag=v1.2.3   # stop it. If everyone was offered it, the one before is the latest again
gh workflow run rollout.yml -f action=now -f tag=v1.2.3    # no wait, for a fix that people need. The trial still has to pass
gh workflow run rollout.yml -f action=next                 # make the next release if nothing stops it, and say what does
```

Starting a run isn't the end of it: check with `gh run list --workflow rollout.yml` that it passed. After `next`, `gh run view` says what was made, or what stopped it. A release that's tagged and not
published yet can be held once it is: nobody is offered it for a day. Everything made after a stopped release has the same fault, so none of
it is offered until notes say "Puts right v1.2.3": hold the ones on trial too, and put it right in the next. Whoever has installed a release that's taken back keeps it, since a database only
goes forward, and so does Docker's `:latest` if it changed the database: put it right in a new one, which is then tried on both.
`python -m scripts.upkeep` lists what's stuck: failed runs, pull requests that passed and weren't merged, a release that
failed its trial, finished work nobody released. Each line says whose it is: `session` for whoever keeps the project going,
`owner`, or `nobody` when it only needs time: a dependency update that didn't pass and will come again in its next version, or a new
action, base image or Claude Code that was first proposed under five days ago, which `scripts.land` doesn't merge before either. After a week
without passing an update is the owner's. What someone outside the project wrote is there by its number and who wrote it.
On the maintainer's own computer it also has an iPhone version that waits on TestFlight, and says when the daily checks have stopped.

Work that nobody asked for by name goes on a branch `claude/...`, or `issue-NUMBER` for a fault someone reported. For these, and for anything a
Claude session in the cloud opened, `scripts.land` merges it when it's small and in ordinary parts of the app, and leaves it to the owner when it
touches the files `scripts/issues/policy.py` keeps for them, or what's named in `scripts/held.py`. After their yes, the label `owner approved`
lets it through.
The daily check may fix a fault that it comes across like that too, one each time it runs, when there was something on the list to do.

CI fails on a change that alters what's in someone's records, or hides any of it. If that's the intention (a unit, a corrected
value), the maintainer approves a line in `EXPECTED` in `scripts/upgrade_trial.py`, and says when that release goes out.

To try the apps before releasing, download them from a pull request's CI run (its artifacts), or build them with
Actions → Release → Run workflow.
