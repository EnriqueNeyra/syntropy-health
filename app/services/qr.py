"""QR codes for pairing: drawn here, as an SVG the page shows as it is, so the link never goes to anyone else's service."""

from __future__ import annotations


def pairing_qr(link: str) -> str:
    """An SVG of ``link``, for a phone's camera (or the app's scanner) to read off the screen. Black on white with its
    quiet zone, whatever the page's theme: cameras read that best."""
    import segno

    return segno.make(link, error="m", micro=False).svg_inline(scale=6, border=4, dark="#000", light="#fff",
                                                               title="Pairing code")
