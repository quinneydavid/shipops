"""ShipOps' own GitHub App, created from a manifest (GitHub's "create an App from a manifest" flow). Two kinds of click,
nothing to copy or type:
  1. /setup/github-app posts the manifest; the owner presses Create on GitHub. GitHub sends them back to
     /setup/github-app/done, where ShipOps exchanges the one-time code (only for a state it issued), stores the key in
     secrets.store and shows an Install button per account and organization.
  2. Install on each one. A personal account also authorizes the App during the install, which gives ShipOps a
     self-renewing user token (the only way to create repos there). GitHub sends them back to /setup/github-app/installed.
"""
from __future__ import annotations

import html
import json
import secrets

PERMISSIONS = {
    "contents": "write", "pull_requests": "write", "workflows": "write", "metadata": "read",
    "checks": "read", "statuses": "read", "actions": "read",
    "administration": "write",                      # create repos from the template, protect main
    "organization_self_hosted_runners": "write",    # ARC runner scale sets
}


def manifest(name: str, public_url: str) -> dict:
    base = public_url.rstrip("/")
    # public: GitHub only lets a PRIVATE App be installed on the account that owns it. ShipOps works across the owner's
    # accounts and orgs, so the App must be installable elsewhere; an install only ever gives access to the account
    # that installs it, and nobody else's install gives this App's owner anything they did not choose.
    return {"name": name, "url": base, "redirect_url": f"{base}/setup/github-app/done", "public": True,
            "hook_attributes": {"url": f"{base}/setup/github-app/hook", "active": False},   # ShipOps polls; no webhooks
            "setup_url": f"{base}/setup/github-app/installed", "setup_on_update": True,    # back to ShipOps after an install
            # installing also asks the person to authorize the App: ShipOps gets a self-renewing user token, which is the
            # only way to create repos in a personal account (no personal access token to make or renew)
            "callback_urls": [f"{base}/setup/github-app/installed"], "request_oauth_on_install": True,
            "default_permissions": PERMISSIONS, "default_events": []}


def new_app_url(owner: str, kind: str, state: str) -> str:
    """GitHub's 'register an App from a manifest' page: under an organization, or under a personal account."""
    base = f"https://github.com/organizations/{owner}/settings/apps/new" if kind == "org" else "https://github.com/settings/apps/new"
    return f"{base}?state={state}"


def start_page(org: str, name: str, public_url: str, state: str | None = None,
               owners: list[tuple[str, str]] | None = None) -> str:
    """A page that posts the manifest to GitHub. `owners` = [(account, kind)], the first is the default (git.app_owner,
    else git.org); the owner picks which account owns the App. Holds no secret."""
    state = state or secrets.token_urlsafe(16)
    owners = owners or [(org, "org")]
    m = html.escape(json.dumps(manifest(name, public_url)), quote=True)
    opts = "".join(f'<option value="{html.escape(new_app_url(a, k, state), quote=True)}">{html.escape(a)} ({"organization" if k == "org" else "personal account"})</option>'
                   for a, k in owners)
    pick = (f'<p><label>Owned by <select id="o" onchange="document.getElementById(\'f\').action=this.value">{opts}</select></label></p>'
            '<p style="color:#59636e;font-size:13px">The owner is where you manage the App. It can be installed on all your accounts and organizations either way. For a personal account, sign in to GitHub as that account first.</p>'
            if len(owners) > 1 else "")
    perms = "".join(f"<li><code>{html.escape(k)}</code>: {v}</li>" for k, v in PERMISSIONS.items())
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ShipOps GitHub App</title><style>body{{font:15px/1.5 system-ui,sans-serif;max-width:640px;margin:32px auto;padding:0 16px;color:#1f2328}}
button{{background:#1f883d;color:#fff;border:0;border-radius:6px;padding:10px 16px;font-size:15px}}code{{background:#f6f8fa;padding:1px 4px;border-radius:4px}}</style></head>
<body><h1>Create the ShipOps GitHub App</h1>
<p>Press the button, then <b>Create</b> on GitHub. ShipOps stores the App's key itself and then shows an <b>Install</b> button for each account and organization. Nothing to copy or type.</p>
<p>The App is named <b>{html.escape(name)}</b> (you can change the name on GitHub's page; it must be unique on GitHub). No webhooks. Installable on your other accounts and organizations; each install covers only that account. Permissions:</p><ul>{perms}</ul>
{pick}<form id="f" method="post" action="{html.escape(new_app_url(owners[0][0], owners[0][1], state), quote=True)}">
<input type="hidden" name="manifest" value="{m}"><button type="submit">Continue on GitHub</button></form></body></html>"""


def page(title: str, body: str) -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ShipOps GitHub App</title><style>body{{font:15px/1.5 system-ui,sans-serif;max-width:640px;margin:32px auto;padding:0 16px;color:#1f2328}}
a.b{{display:inline-block;background:#1f883d;color:#fff;border-radius:6px;padding:8px 14px;text-decoration:none;margin:4px 6px 4px 0}}
a.g{{background:#f6f8fa;color:#1f2328;border:1px solid #d1d9e0}}.row{{display:flex;justify-content:space-between;gap:8px;border-top:1px solid #d1d9e0;padding:8px 0}}
.ok{{color:#1a7f37}}.no{{color:#9a6700}}.err{{color:#d1242f}}</style></head><body><h1>{html.escape(title)}</h1>{body}</body></html>"""


def status_page(title: str, st: dict, slug: str | None, note: str = "") -> str:
    """After create / after an install: every account, installed or not, with its Install / Configure button."""
    rows = []
    for a in st.get("accounts") or []:
        state = '<span class="ok">installed</span>' if a.get("installed") else '<span class="no">not installed</span>'
        btns = "".join(f'<a class="b{" g" if l.get("kind") == "ghost" else ""}" href="{html.escape(l["url"], quote=True)}">{html.escape(l["label"])}</a>'
                       for l in a.get("links") or [] if l["url"].startswith("https://github.com/"))
        rows.append(f'<div class="row"><div><b>{html.escape(a["account"])}</b> <span style="color:#59636e">'
                    f'{"organization" if a.get("kind") == "org" else "personal account"}</span><br>{state}</div><div>{btns}</div></div>')
    return page(title, (f"<p>{note}</p>" if note else "") + "".join(rows)
                + '<p style="margin-top:16px"><a class="b g" href="/#/settings">Back to Settings</a></p>')
