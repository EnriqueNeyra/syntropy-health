<div align="center">

<img src="app/static/img/icon.svg" alt="" width="80" height="80">

# Syntropy Health

**All your health data in one place, on your own computer.**<br>
MyChart and other patient portals, Apple Health, Oura, WHOOP and Garmin. Free, open source and self-hosted.

<a href="https://health.syntropylabs.io/download/mac"><img src=".github/images/buttons/mac.svg" alt="Download for Mac" height="44"></a>&nbsp;
<a href="https://health.syntropylabs.io/setup/#windows"><img src=".github/images/buttons/windows.svg" alt="Download for Windows" height="44"></a>&nbsp;
<a href="https://apps.apple.com/us/app/syntropy-health-export-sync/id6817550646"><img src=".github/images/buttons/iphone.svg" alt="Get the iPhone app on the App Store" height="44"></a>

[Linux and Docker](#install) · [Website](https://health.syntropylabs.io/) · [Setup guide](https://health.syntropylabs.io/setup/) · [How it works](https://health.syntropylabs.io/docs/) · [Changelog](CHANGELOG.md)

[![Latest release](https://img.shields.io/github/v/release/EnriqueNeyra/syntropy-health?label=release&color=0969da)](https://github.com/EnriqueNeyra/syntropy-health/releases/latest)
[![Tests](https://img.shields.io/github/actions/workflow/status/EnriqueNeyra/syntropy-health/ci.yml?branch=main&label=tests)](https://github.com/EnriqueNeyra/syntropy-health/actions/workflows/ci.yml)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-0a7a5a)](LICENSE)
[![SMART on FHIR](https://img.shields.io/badge/SMART_on_FHIR-R4-e8590c)](https://hl7.org/fhir/R4/)
[![MCP server](https://img.shields.io/badge/MCP-server-7048e8)](https://health.syntropylabs.io/mcp/)

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/images/overview-dark.webp">
    <img src=".github/images/overview.webp" alt="The Overview in Syntropy Health: last night's sleep, resting heart rate and steps, what has changed, lab results out of range, conditions and medications" width="1120">
  </picture>
</p>

## Connect what you already use

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/images/connects-dark.webp">
  <img src=".github/images/connects.webp" alt="Patient portals: MyChart, Oracle Health, athenahealth and healow. Phone and wearables: Apple Health, Oura, WHOOP and Garmin. Files: lab reports, medical records, CTs, MRIs and X-rays, and an Apple Health export. AI: Claude, OpenAI, Gemini and Ollama." width="1120">
</picture>

Sign in with the login you already have, and new data keeps coming in. There's no developer account to register. Garmin
takes a key you make in Garmin Connect, and healow asks you to sign in for each update. Patient portals work with hospitals and
clinics in the United States. [What each one brings in](https://health.syntropylabs.io/#integrations)

## See it all together

<table>
  <tr>
    <td width="50%" valign="top">
      <b>Lab results</b><br>Years of them, from every hospital, on one chart.<br>
      <picture><source media="(prefers-color-scheme: dark)" srcset=".github/images/trends-dark.webp"><img src=".github/images/trends.webp" alt="Five years of hemoglobin A1c results on a chart, with the lab's reference range"></picture>
    </td>
    <td width="50%" valign="top">
      <b>Sleep</b><br>Night by night, from your ring, band or watch.<br>
      <picture><source media="(prefers-color-scheme: dark)" srcset=".github/images/sleep-dark.webp"><img src=".github/images/sleep.webp" alt="Thirty nights of deep, light and REM sleep from an Oura Ring"></picture>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <b>Workouts</b><br>Training load and weekly volume.<br>
      <picture><source media="(prefers-color-scheme: dark)" srcset=".github/images/workouts-dark.webp"><img src=".github/images/workouts.webp" alt="Training load this week against a usual week, and hours of exercise week by week"></picture>
    </td>
    <td width="50%" valign="top">
      <b>Ask</b><br>Answers from your own records.<br>
      <picture><source media="(prefers-color-scheme: dark)" srcset=".github/images/ask-dark.webp"><img src=".github/images/ask.webp" alt="Ask answering a question about A1c and sleep from the person's own records, with a table of results"></picture>
    </td>
  </tr>
</table>

<sub>The person in these pictures is made up.</sub>

## Private by design

- **It stays with you.** Records go straight from the hospital or device to your computer. There's no account to make with us.
- **Encrypted.** Your records are encrypted on disk with AES-256, and opening the app takes your password. A phone or another
  computer connects only after you pair it with a code. On Linux and Docker,
  [keep the key apart from the data](.github/SECURITY-MODEL.md#where-the-key-lives).
- **AI is optional.** It can read your records but never change them. With a model on your own computer, nothing leaves your
  network. With an online one, such as Claude, what it looks up goes to that company, and the app asks you first.
- **Yours to take.** Back it up on a schedule, print a summary for a visit, or export everything as FHIR or CSV.

When you sign in to a hospital or a wearable, the sign-in has to come back to a fixed web address. Syntropy Labs runs a small
[relay](cloudflare-worker) that passes it on to your computer. It stores no sign-ins, and your records never go through it. For
Oura and WHOOP you can use a developer app of your own instead. More in the [security model](.github/SECURITY-MODEL.md) and the
[network model](.github/NETWORK-MODEL.md).

## Install

Put it on one computer. It doesn't have to stay on: your phone, hospitals and wearables catch up once it's back. To try it without
any records of your own, choose **Look around with sample data**.

**Mac** (Apple silicon, macOS 12 or later): [download the app](https://health.syntropylabs.io/download/mac) and open it.

**Windows** (10 or 11): use the [installer](https://health.syntropylabs.io/setup/#windows), or in PowerShell:

```powershell
irm https://health.syntropylabs.io/install.ps1 | iex
```

**Linux** ([the script](scripts/install.sh)):

```sh
curl -fsSL https://health.syntropylabs.io/install.sh | sudo sh
```

**Docker**, with your server's own address in place of `192.168.1.10`:

```sh
docker run -d --name syntropy-health --restart unless-stopped \
  -p 127.0.0.1:8000:8000 -p 8443:8443 \
  -e SYNTROPY_NETWORK_ADDRESS=192.168.1.10 \
  -v syntropy-data:/data ghcr.io/enriqueneyra/syntropy-health
```

On Linux and Docker, then open <http://localhost:8000> on that computer. Has it no screen? `sudo syntropy-health info`, or
`docker exec syntropy-health syntropy-health info`, shows the address to open on another computer, and its code. Port 8443 is for
your phone and other computers. There's a [docker-compose.yml](docker-compose.yml) too.

**Phone:** the [iPhone app](https://apps.apple.com/us/app/syntropy-health-export-sync/id6817550646) sends what's in Apple Health. On
Android, open Syntropy Health in your phone's browser.

<a id="uninstalling"></a>The [setup guide](https://health.syntropylabs.io/setup/) goes through each step. The
[server guide](https://health.syntropylabs.io/server/) covers backups, updates, using it away from home and uninstalling.

## Contributing

Bug reports, ideas and pull requests are welcome: start with [CONTRIBUTING.md](.github/CONTRIBUTING.md), and please keep real
health information out of issues. Report security problems [privately](.github/SECURITY.md).

Syntropy Health is made by [Enrique Neyra](https://github.com/EnriqueNeyra), an engineer in San Diego. The code here is
[AGPL-3.0](LICENSE); the name and logo are Syntropy Labs' own ([NOTICE](NOTICE)), and the phone apps are free but not open source. It isn't a
medical device and doesn't give medical advice.
