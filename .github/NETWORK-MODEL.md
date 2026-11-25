# Who can reach your server over a network

This is the threat model for Syntropy Health on a network: who can reach the server, what they get, and what it can't
protect. [SECURITY-MODEL.md](SECURITY-MODEL.md) covers the data on disk.

Reporting a problem: see [SECURITY.md](SECURITY.md).

## The short version

- **The computer the server runs on** opens it at `http://localhost:8000`, as it always has. Nothing else can use that
  address: it listens on `127.0.0.1` only.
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
| **Anyone on the same network as the server**, at home, a café or an airport, with network access on | A TLS connection to port 8443, and only the pairing routes: they can ask to pair with a code they don't have. Guesses are limited per address and overall, and codes last ten minutes (an invitation, a week). Port 8000 doesn't answer them at all |
| **The same, with network access off** | Nothing. Only `127.0.0.1` listens |
| **Someone in between a paired device and the server** (a hostile Wi-Fi, a compromised router) | Nothing readable or changeable. The device refuses any key but the one it paired with, and says the server isn't the one it paired with |
| **Someone in between while a phone pairs by scanning the QR code** | Nothing: the code carries the server's key |
| **Someone in between while a device pairs with a typed code** | Nothing, unless they guess the 12-character code (about 60 bits) before it expires. The device sends a challenge first, and only the server that made the code can answer it for the key the device sees (`POST /api/devices/pair/hello`). The code is sent only after that |
| **Someone in between while a browser pairs** (only if the owner allows browsers) | Possibly the code, and what's typed after it, if the person accepts their certificate warning. A browser can't check the server's key the way the apps do. Browsers are off by default for this reason |
| **A stolen phone that was paired** | What a phone gets: the person it sends for, through its app. Remove it in Sources → Phones & watches, or in Settings → Security for a computer or browser |
| **A paired computer or browser in someone else's hands** | The sign-in screen. They still need a password |
| **An AI app with a token** (Settings → AI) | The MCP tools at `/mcp`, through the door too, and nothing else. It has to trust the server's certificate, which the apps do by pinning; most AI apps need it added to the system's trusted certificates or a proxy of your own |

## How pairing works

1. The server makes a P-256 key the first time it runs, and a certificate for it that it signs itself, valid 397 days and
   renewed over the same key a month before it ends. Both are kept in the encrypted database, so a backup restored on
   another computer is the same server to everything paired with it.
2. Devices pin the key, not the certificate: the SHA-256 of its SubjectPublicKeyInfo. Renewing the certificate changes
   nothing for them. The name or address a device reaches the server by doesn't matter either.
3. A pairing code is 12 characters, works once, and lasts ten minutes (an invitation, a week).
   - **Scanned**, the QR code is a link carrying the server's address, the code and the key.
   - **Typed**, the device connects, notes the key it's shown, and asks the server to prove it made the code: the answer is
     an HMAC of the device's nonce and that key, keyed by the code's hash. A server in between holds another key and,
     without the code, can't make the answer for it.
4. Phones get a token that is their sign-in for the person they send for. Computers and browsers get a token that only
   lets them through the door.

## Setting up a server with no screen

A Linux home server or a Docker container has no window to set it up in, and the door answers paired devices only. Until
it's set up, its one-time setup code (in its log, and from `syntropy-health info` on it) pairs another computer: in the Mac
or Windows app, choose *Join your household's Syntropy Health* and type the server's address and the setup code. A browser
can do the same at the server's `https://` address, after a certificate warning. Then choose the password. Once a password
exists, the setup code pairs nothing.

## Docker and reverse proxies

- Publish port 8000 to `127.0.0.1` only, and 8443 to the network, as `docker-compose.yml` does:
  `-p 127.0.0.1:8000:8000 -p 8443:8443`. Set `SYNTROPY_NETWORK_ADDRESS` to the address phones should use (a container
  can't see the host's).
- A reverse proxy with its own HTTPS certificate in front of port 8000 keeps working for browsers, as before: it's a
  way in you've chosen and run yourself, and the server's other rules (passwords, `FORWARDED_ALLOW_IPS`) apply to it.
  Phones and the desktop apps still pair through the door, because they pin the server's own key.

## What this can't do

- Protect against someone who has the computer the server runs on, or its administrator account.
- Make a browser check the server's key. That's why the apps are the way in, and browsers are off unless you turn them on.
- Hide that something answers on port 8443, or which software it is: pairing has to be reachable to work.
- Stop someone on the network from making the server busy.
- Protect a server you've put on the internet directly. Use Tailscale, which works with the door as it is.
