<div align="center">

<img src="app/static/img/icon.svg" alt="" width="72" height="72">

# Syntropy Health

**A self-hosted personal health record.** Connect MyChart and your other patient portals, Apple Health, Oura, WHOOP and Garmin,
and see all your health data in one place, on your own computer.

<a href="https://health.syntropylabs.io/download/mac"><img src="https://img.shields.io/badge/Download_for_Mac-3D444D?style=for-the-badge&logo=apple&logoColor=white" alt="Download for Mac" height="32"></a>
<a href="https://health.syntropylabs.io/setup/#windows"><img src="https://img.shields.io/badge/Download_for_Windows-3D444D?style=for-the-badge" alt="Download for Windows" height="32"></a>
<a href="https://apps.apple.com/us/app/syntropy-health-export-sync/id6817550646"><img src="https://img.shields.io/badge/Get_the_iPhone_app-3D444D?style=for-the-badge&logo=appstore&logoColor=white" alt="Get the iPhone app on the App Store" height="32"></a>

[Linux and Docker](#get-started) · [Website](https://health.syntropylabs.io/) · [Setup guide](https://health.syntropylabs.io/setup/) · [Changelog](CHANGELOG.md)

[![Latest release](https://img.shields.io/github/v/release/EnriqueNeyra/syntropy-health?label=release)](https://github.com/EnriqueNeyra/syntropy-health/releases/latest)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue.svg)](LICENSE)

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/overview-dark.webp">
    <img src=".github/images/overview.webp" alt="The Overview in Syntropy Health: last night's sleep, resting heart rate and steps, what has changed, lab results out of range, conditions and medications" width="1120">
  </picture>
</p>

It's free and open source. You don't need an account with us, and we never receive your records. It's in beta. It isn't a
medical device and doesn't give medical advice.

## What it connects to

- **Patient portals in the United States:** about 2,700 hospitals and clinics on Epic (MyChart) or Oracle Health, and
  athenahealth practices. Sign in to your portal, and new results keep coming in. About 17,000 eClinicalWorks (healow)
  practices work too, but you sign in again for each update. The VA and the Indian Health Service aren't supported.
- **Apple Health and Apple Watch,** through the free [iPhone app](https://apps.apple.com/us/app/syntropy-health-export-sync/id6817550646).
  It sends new data to your computer in the background. An Android app is on the way.
- **Oura, WHOOP and Garmin.** Fitbit and Pixel Watch need [some setup of your own](https://health.syntropylabs.io/server/#wearables).
- **Files:** records from any portal (FHIR or C-CDA), lab reports as a PDF or a photo, and scans (DICOM).
- **AI:** models on your computer with Ollama or LM Studio, your own API key, or apps like Claude and Cursor through MCP.

## What it does

- **Everything together.** Labs, medications, conditions, visits and notes from all your patient portals, next to your sleep,
  heart rate and workouts. If two sources have the same result, you see it once.
- **Lab results over the years.** Each test on a chart, with the lab's own range and where every result came from.
- **Questions.** Ask an AI about your records: one on your own computer, or one you already use. It can look things up, but
  can't change anything. Everything else works without AI.
- **Family.** Keep a record for each person, and choose who can see it.
- **Export.** Print a summary for a doctor's visit, or take your records with you as FHIR or CSV.
- **Scans.** Open your CTs, MRIs and X-rays. For viewing, not diagnosis.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/sources-dark.webp">
    <img src=".github/images/sources.webp" alt="Sources: two clinics, an iPhone with Apple Health, an Oura Ring and WHOOP, all up to date" width="400">
  </picture>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/sleep-dark.webp">
    <img src=".github/images/sleep.webp" alt="Thirty nights of deep, light and REM sleep from an Oura Ring" width="400">
  </picture>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/trends-dark.webp">
    <img src=".github/images/trends.webp" alt="Five years of hemoglobin A1c results on a chart, with the lab's reference range" width="400">
  </picture>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/ask-dark.webp">
    <img src=".github/images/ask.webp" alt="Ask answering a question about A1c and sleep from the person's own records, with a table of results" width="400">
  </picture>
</p>

<sub>The person in these pictures is made up.</sub>

## Get started

**Mac** (Apple silicon, macOS 12 or later): [download the app](https://health.syntropylabs.io/download/mac).

**Windows** (10 or 11), in PowerShell:

```powershell
irm https://health.syntropylabs.io/install.ps1 | iex
```

Or [download the installer](https://health.syntropylabs.io/download/windows). It isn't signed yet, so Windows may say it
"protected your PC". Choose **More info**, then **Run anyway**.

**Linux:**

```sh
curl -fsSL https://health.syntropylabs.io/install.sh | sudo sh
```

**Docker:**

```sh
git clone https://github.com/EnriqueNeyra/syntropy-health && cd syntropy-health
mkdir data && docker compose up -d
```

On Linux and Docker, open <http://localhost:8000> on that computer to set it up. If you'd like to see it first, choose
**Look around with sample data**.

The [setup guide](https://health.syntropylabs.io/setup/) has each step, a server without a screen and your phone included.
<a id="uninstalling"></a>The [server guide](https://health.syntropylabs.io/server/) covers backups, updates, using it away from
home, and uninstalling.

## Privacy

- Your records go straight from the hospital or device to your computer. Signing in to Oura or WHOOP passes through a
  [small relay](cloudflare-worker) of ours, which keeps nothing from it.
- The database is encrypted, and opening the app takes a password. Phones and other computers have to be paired first.
- An AI outside your network sees what you ask and what it looks up, so each person is asked before that happens.
- Keep a [backup](https://health.syntropylabs.io/server/#backups) somewhere else. We can't recover your records for you.

More: [what the encryption protects, and what it can't](.github/SECURITY-MODEL.md) and
[who can reach your server](.github/NETWORK-MODEL.md).

## Contributing

Bug reports, ideas and pull requests are welcome. Start with [CONTRIBUTING.md](.github/CONTRIBUTING.md), and please keep real
health information out of issues. Report security problems [privately](.github/SECURITY.md).

## License

[AGPL-3.0](LICENSE). The name and logo aren't included: see [NOTICE](NOTICE). The phone apps aren't open source.
