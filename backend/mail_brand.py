"""Shared branding for AttenDx transactional mail."""
from pathlib import Path
from html import escape

LOGO = Path(__file__).resolve().parent.parent / "public/assets/attendx-logo-symbol.png"


def add_branded_body(message, title, content_html):
    logo = (
        '<img src="cid:attendx-logo" width="42" height="42" alt="" '
        'style="vertical-align:middle;margin-right:12px">'
        if LOGO.is_file() else ""
    )
    message.add_alternative(
        '<div style="font-family:Arial,sans-serif;background:#faf5ed;padding:20px;color:#342920">'
        '<div style="max-width:580px;margin:auto;background:white;border:1px solid #ead9c8;border-radius:16px;overflow:hidden">'
        '<div style="background:#883e20;padding:22px;color:white">'
        f'{logo}<strong style="font-size:23px;vertical-align:middle">AttenDx</strong></div>'
        f'<div style="padding:25px;line-height:1.6"><h1 style="font-size:23px;line-height:1.25;margin:0 0 16px">{escape(title)}</h1>'
        f'{content_html}<p style="margin:24px 0 0;color:#804222;font-weight:bold">AttenDx team</p></div></div></div>',
        subtype="html",
    )
    if logo:
        message.get_body(preferencelist=("html",)).add_related(
            LOGO.read_bytes(), maintype="image", subtype="png", cid="<attendx-logo>"
        )
