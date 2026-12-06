"""QR codes for pairing: drawn here, as an SVG the page shows as it is, so the link never goes to anyone else's service."""

from __future__ import annotations


def pairing_qr(link: str) -> str:
    """An SVG of ``link``, for a phone's camera (or the app's scanner) to read off the screen. Black on white with its
    quiet zone, whatever the page's theme: cameras read that best. It has a view box and no size of its own, so it
    scales to the box the page gives it: with a fixed size, a longer link's code was cut off at the box's edge."""
    import segno

    return segno.make(link, error="m", micro=False).svg_inline(scale=6, border=4, dark="#000", light="#fff",
                                                               title="Pairing code", omitsize=True)
