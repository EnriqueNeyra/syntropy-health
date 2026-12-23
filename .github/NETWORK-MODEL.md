# Who can reach your server over a network

This is the threat model for Syntropy Health on a network: who can reach the server, what they get, and what it can't
protect. [SECURITY-MODEL.md](SECURITY-MODEL.md) covers the data on disk.

Reporting a problem: see [SECURITY.md](SECURITY.md).

## The short version

- **The computer the server runs on** opens it at `http://localhost:8000`, as it always has. Nothing else can use that
  address: it listens on `127.0.0.1` only. In Docker, where the port has to listen inside the container, the server
  itself answers only the machine running Docker ([Docker and reverse proxies](#docker-and-reverse-proxies)).
- **Every other device comes in through the network door**: HTTPS, on port 8443, with a key the server makes itself. The
  door is open only while network access is on (in the Mac and Windows apps, *Let your phone and other devices connect*;
  on a home server, `--host`).
- **Only devices paired with the server get past the door.** A device that isn't paired can reach pairing and nothing
  else: no pages, no sign-in screen to guess at, nothing about whose records are here. That holds on any network the
  computer joins, including public Wi-Fi, so it doesn't matter which network a laptop running the server is on.
- **Pairing proves the server to the device.** The pairing code (scanned as a QR code, or typed) tells the phone or
  computer which key the server holds, and from then on it talks only to the server with that key. Nothing in between can
  stand in for it, read what's sent, or change it.
- **Pairing a computer or browser lets it through the door, nothing more.** Whoever uses it still signs in with their
  own password. A phone's pairing is its sign-in, as before, for the person it was paired for.
- **No Syntropy service is involved.** The key, the certificate and every pairing stay on your server.

## Who might reach the server

| Who | What they get |
|---|---|
| **Anyone on the same network as the server**, at home, a café or an airport, with network access on | A TLS connection to port 8443, and only the pairing routes: they can ask to pair with a code they don't have. Wrong tries are limited per address, and codes last ten minutes (an invitation, a week). They learn that this is Syntropy Health, its version, a random id for the server, and whether it has been set up. Port 8000 turns them away |
| **The same, with network access off** | Nothing. Only `127.0.0.1` listens |
| **Someone in between a paired device and the server** (a hostile Wi-Fi, a compromised router) | Nothing readable or changeable. The device refuses any key but the one it paired with, and says the server isn't the one it paired with |
| **Someone in between while a phone pairs by scanning the QR code** | Nothing: the code carries the server's key |
| **Someone in between while a device pairs with a typed code** | Nothing, unless they guess the code before it expires: 12 characters (about 60 bits) for ten minutes, 16 (about 80 bits) for an invitation's week. The device first names the code by a hash of it, which is what guesses can be tried against, and sends a challenge; only the server that made the code can answer it for the key the device sees (`POST /api/devices/pair/hello`). The code itself is sent only after that |
| **Someone in between while a browser pairs** (only if the owner allows browsers, or while a new server is being set up from one) | Possibly the code, and what's typed after it, if the person accepts their certificate warning. A browser can't check the server's key the way the apps do. Browsers are off by default for this reason |
| **A stolen phone that was paired** | What its app shows: everything the account that paired it can see, or only the person it sends for when someone else paired it for them. What can't be undone, and what gives someone or something else lasting access (pairing another device, an AI app's token, sharing a record, an AI's address or key), takes the account's password there. Remove it in Sources → Phones & watches (a computer or browser: Settings → Security) |
| **A paired computer or browser in someone else's hands** | The sign-in screen. They still need a password |
| **An AI app with a token** (Settings → AI) | The MCP tools at `/mcp`, through the door too, and nothing else. It has to trust the server's certificate, which the apps do by pinning; most AI apps need it added to the system's trusted certificates or a proxy of your own |

## How pairing works

1. The server makes a P-256 key the first time it runs, and a certificate for it that it signs itself, valid 397 days and
   renewed over the same key a month before it ends (a server left running reopens its door with the new one). Both are
   kept in the encrypted database, so a backup restored on another computer is the same server to everything paired
   with it. If the key can't be read any more, the server says so and keeps the door shut rather than quietly becoming a
   different server; `syntropy-health key new-door` starts over, and every device pairs again.
2. Devices pin the key, not the certificate: the SHA-256 of its SubjectPublicKeyInfo. Renewing the certificate changes
   nothing for them. The name or address a device reaches the server by doesn't matter either.
3. A pairing code is 12 characters, works once, and lasts ten minutes. An invitation lasts a week and is 16.
   - **Scanned**, the QR code is a link carrying the server's address, the code and the key.
   - **Typed**, the device connects, notes the key it's shown, and asks the server to prove it made the code: the answer is
     an HMAC of the device's nonce and that key, keyed by the code's hash. A server in between holds another key and,
     without the code, can't make the answer for it.
4. Phones get a token that is their sign-in for the person they send for. Computers and browsers get a token that only
   lets them through the door.
5. A device or an AI app that's removed stays removed whichever backup of the same server is restored: the restored
   database is told what the one before it had recorded as removed. What nothing records as removed can connect again, as on
   another computer or when a restore is undone. The check before restoring says how many devices and AI apps that is.

## Setting up a server with no screen

A Linux home server or a Docker container has no window to set it up in, and the door answers paired devices only. Until
it's set up, its setup code (16 characters, new each time the server starts; in its log, and from `syntropy-health info`
on it) pairs another computer: in the Mac or Windows app, choose *Join your household's Syntropy Health* and type the
server's address and the setup code. A browser can do the same at the server's `https://` address, after a certificate
warning. Then choose the password. Once a password exists, the setup code pairs nothing, and `syntropy-health pair` on the
server makes a code for another computer when there's none to make it from.

## Docker and reverse proxies

- Publish port 8000 to `127.0.0.1` only, and 8443 to the network, as `docker-compose.yml` does:
  `-p 127.0.0.1:8000:8000 -p 8443:8443`. Set `SYNTROPY_NETWORK_ADDRESS` to the address phones should use (a container
  can't see the host's).
- The server doesn't rely on that alone. On port 8000 it answers the machine running Docker, asked for as `localhost`, and
  turns everything else away, so a port published more widely (`-p 8000:8000`, an older compose file) stops answering
  until it's published to `127.0.0.1`. `SYNTROPY_PLAIN_HTTP_FROM` names other addresses or networks that may use it.
- Until a password exists, and for the list of names on the sign-in page, port 8000 also has to be asked for by a name of
  the server's own: `localhost`, an address, this computer's name on the home network or Tailscale, `syntropyhealth.local`
  or `SYNTROPY_NETWORK_ADDRESS`. That keeps a web page with some other name pointed at your computer from asking.
  `SYNTROPY_ALLOWED_HOSTS` adds names (comma-separated). Through a reverse proxy on another address, named in
  `FORWARDED_ALLOW_IPS`, any home-network name will do. Through one on this computer it won't, because a web page open here
  looks the same to the server: set up at `localhost`, or add the proxy's name. In a container, the machine running Docker
  can't be told from a proxy on it either, so once a proxy on another address is named, a page open there can use any
  home-network name too.
- A reverse proxy with its own HTTPS certificate in front of port 8000 keeps working for browsers, once
  `FORWARDED_ALLOW_IPS` has its address as the server sees it, or its network (`172.18.0.0/16`). A container's name doesn't
  work there. It's a way in you've chosen and run yourself, and the server's other rules (passwords) apply to it. Another
  device that says it's passing a request on is turned away, unless the setting is `*`. The page then says which address
  the server saw, to someone on the home network, and the server's log always does. Don't publish port 8000 to anything
  but the proxy.
  Phones and the desktop apps still pair through the door, because they pin the server's own key.

## What this can't do

- Protect against someone who has the computer the server runs on, or its administrator account.
- Make a browser check the server's key. That's why the apps are the way in, and browsers are off unless you turn them on.
- Hide that something answers on port 8443, or which software it is: pairing has to be reachable to work.
- Stop someone on the network from getting in the way. The door closes connections that send nothing and limits how
  many one address holds, so this computer's own page keeps working, but a device there can still slow pairing down or
  use up an address's tries (Docker Desktop shows every device as one address).
- Protect a server you've put on the internet directly. Use Tailscale, which works with the door as it is.
- Check the key before the first request on Windows, when Windows itself trusts the certificate shown at the joined
  server's address (a company's or an antivirus program's inspection certificate, or one issued by mistake for that
  name). WebView2, which draws the Windows window, only lets the app judge certificates Windows distrusts. The app reads
  back the certificate each page of that server came over and leaves at once if it isn't the paired key, but by then the
  window's first request has gone: the one-time ticket that gives the window its cookie for the door. Someone holding
  such a certificate, in between, could use it within its minute to get through the door as that computer, and would
  still face the sign-in page. The app's own token is only ever sent to the paired key. A Mac checks every connection
  before it's used.
- The same, for the web app shown inside the Android app: Android only asks the app about certificates it distrusts. The
  Android app checks the key of each page of the server as it arrives and leaves if it isn't the paired one, but the
  page's first request, with the phone's sign-in for the web app, has gone by then. That needs a certificate Android
  trusts for the server's address, which nobody can get for a home-network address or a `.local` name. Everything else
  the Android app sends (syncs, pairing) checks the key first, and the iPhone app checks every connection.
