#!/usr/bin/env python3
"""Get a fresh Twitch OAuth token pair locally and write it to .env.

No third-party token generator involved: this runs Twitch's authorization-code
flow on localhost, exchanges the code directly with id.twitch.tv, validates
the result, and updates .env. Tokens/secret are never printed.

Before running, in the Twitch Developer Console (your app -> Manage):
  1. Reset the client secret (New Secret) if the old one leaked/was committed.
  2. Register this exact OAuth Redirect URL (or pass --redirect-uri to match yours):
         http://localhost:3000
     Type it into the existing Redirect URLs field — do NOT click "Add" first
     (Add only appends another, blank field, which then fails validation and
     your URL vanishes on refresh). Remove any blank fields, then click Save.
  3. Put your Client ID (and, if you like, the NEW secret) in .env first —
     copy .env.example to .env. Anything missing is prompted for inline
     (the secret via a hidden prompt). TWITCH_STREAMER_ID / TWITCH_BOT_ID
     already in .env are only used to warn if you authorize the wrong account.

Usage:
    .\\venv\\Scripts\\python.exe scripts\\get_twitch_token.py [--preset both|bot|broadcaster]
    .\\venv\\Scripts\\python.exe scripts\\get_twitch_token.py --manual   (approve in browser, paste the redirected URL/code back at the prompt)

Presets (scopes): both = bot + broadcaster (default; single-account setups
where streamer == bot), bot = user:read:chat user:write:chat user:bot,
broadcaster = channel:bot.
"""

import argparse
import getpass
import http.server
import json
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

TOKEN_URL = "https://id.twitch.tv/oauth2/token"
VALIDATE_URL = "https://id.twitch.tv/oauth2/validate"
AUTHORIZE_URL = "https://id.twitch.tv/oauth2/authorize"

PRESETS = {
    "bot": "user:read:chat user:write:chat user:bot",
    "broadcaster": "channel:bot",
    "both": "user:read:chat user:write:chat user:bot channel:bot",
}


def load_env(path):
    """Return .env contents as an ordered dict (missing file -> {})."""
    data = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                data[key.strip()] = value.strip()
    return data


def update_env(path, updates):
    """Write updates into .env, preserving comments/other keys and order."""
    lines = []
    seen = set()
    if os.path.exists(path):
        lines = open(path, encoding="utf-8").read().splitlines()
    out = []
    for line in lines:
        stripped = line.strip()
        key = stripped.split("=", 1)[0].strip() if "=" in stripped and not stripped.startswith("#") else None
        if key in updates:
            out.append(f"{key}={updates[key]}")
            seen.add(key)
        else:
            out.append(line)
    for key, value in updates.items():
        if key not in seen:
            out.append(f"{key}={value}")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(out) + "\n")


def need(env, key, prompt, hidden=False):
    value = env.get(key, "")
    if value and value != "REPLACE_ME":
        return value
    value = getpass.getpass(prompt) if hidden else input(prompt)
    if not value.strip():
        raise SystemExit(f"No value for {key}; aborting (nothing was written).")
    env[key] = value.strip()
    return env[key]


def post_form(url, params):
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"}
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        raise SystemExit(f"POST {url} failed (HTTP {exc.code}): {body}")


def get_json(url, headers):
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        raise SystemExit(f"GET {url} failed (HTTP {exc.code}): {body}")


class CallbackHandler(http.server.BaseHTTPRequestHandler):
    captured = {}

    def do_GET(self):  # noqa: N802 - stdlib handler API
        if self.path.startswith("/favicon.ico"):
            self.send_response(404)
            self.end_headers()
            return
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        type(self).captured = {k: v[0] for k, v in query.items()}
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(
            b"<html><body><h2>MLBattles: Twitch authorization received.</h2>"
            b"<p>You can close this tab and return to the terminal.</p></body></html>"
        )

    def log_message(self, *args):  # keep the terminal quiet
        pass


def wait_for_code(redirect_uri, expected_state):
    parsed = urllib.parse.urlparse(redirect_uri)
    host = parsed.hostname or "localhost"
    port = parsed.port or 3000
    server = http.server.HTTPServer((host, port), CallbackHandler)
    server.timeout = 1
    print(f"Waiting up to 5 minutes for Twitch to redirect to {redirect_uri} ...", flush=True)
    CallbackHandler.captured = {}
    import time

    deadline = time.time() + 300
    while time.time() < deadline and "code" not in CallbackHandler.captured and "error" not in CallbackHandler.captured:
        server.handle_request()  # ignore stray/favicon requests; keep waiting for the real callback
    server.server_close()
    got = CallbackHandler.captured
    if "error" in got:
        raise SystemExit(f"Twitch returned an error: {got.get('error')} - {got.get('error_description', '')}")
    if got.get("state") != expected_state:
        raise SystemExit("State mismatch on callback; aborting (possible CSRF or stale tab).")
    if "code" not in got:
        raise SystemExit("No authorization code in callback; aborting.")
    return got["code"]


def prompt_for_code(expected_state):
    """Manual mode: user pastes the full redirect URL (or just the code value)."""
    print(
        "\nAfter approving in the browser it redirects to localhost (the page may fail to load - that is expected).\n"
        "Copy the FULL address-bar URL (it contains code=...&state=...) and paste it here:",
        flush=True,
    )
    pasted = input("> ").strip()
    if "code=" in pasted:
        query = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query)
        if query.get("state", [None])[0] != expected_state:
            raise SystemExit("State mismatch in pasted URL; aborting (use the URL from THIS run).")
        if "error" in query:
            raise SystemExit(f"Twitch returned an error: {query['error'][0]}")
        return query["code"][0]
    return pasted  # treat the whole input as the bare code


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--env", default=".env", help="Path to .env (default: .env)")
    parser.add_argument(
        "--redirect-uri",
        default="http://localhost:3000",
        help="Must exactly match an OAuth Redirect URL registered in the Twitch Dev Console (default: http://localhost:3000)",
    )
    parser.add_argument("--preset", choices=sorted(PRESETS), default="both")
    parser.add_argument("--no-browser", action="store_true", help="Print the authorize URL instead of opening it")
    parser.add_argument("--manual", action="store_true", help="Don't run a localhost server; prompt to paste the redirect URL/code (run in your own terminal)")
    args = parser.parse_args()

    env = load_env(args.env)
    client_id = need(env, "TWITCH_CLIENT_ID", "Twitch Client ID: ")
    client_secret = need(env, "TWITCH_CLIENT_SECRET", "New Twitch Client Secret (hidden): ", hidden=True)

    state = secrets.token_urlsafe(32)
    authorize_url = AUTHORIZE_URL + "?" + urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": args.redirect_uri,
            "scope": PRESETS[args.preset],
            "state": state,
            "force_verify": "true",
        }
    )
    print(f"\nAuthorize Twitch in your browser (log in as the bot/streamer account), scopes: {PRESETS[args.preset]}")
    print("If Twitch complains about a redirect mismatch, add the redirect URI above in the Dev Console first.")
    if args.no_browser:
        print("\n" + authorize_url + "\n")
    else:
        webbrowser.open(authorize_url)

    try:
        code = prompt_for_code(state) if args.manual else wait_for_code(args.redirect_uri, state)
    except KeyboardInterrupt:
        raise SystemExit("\nAborted; nothing was written.")

    tokens = post_form(
        TOKEN_URL,
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": args.redirect_uri,
        },
    )
    access_token = tokens["access_token"]
    refresh_token = tokens["refresh_token"]

    # Validate (prints identity/scopes only — never the tokens themselves).
    info = get_json(VALIDATE_URL, {"Authorization": f"OAuth {access_token}"})
    print(
        f"\nValidated token: login={info.get('login')} user_id={info.get('user_id')} "
        f"expires_in={info.get('expires_in')}s scopes={info.get('scopes')}"
    )
    for key in ("TWITCH_BOT_ID", "TWITCH_STREAMER_ID"):
        expected = env.get(key, "")
        if expected and expected != "REPLACE_ME" and str(info.get("user_id")) != expected:
            print(
                f"WARNING: {key} in {args.env} is {expected} but you authorized "
                f"user_id={info.get('user_id')}. Update {key} or re-run logged in as that account."
            )

    update_env(
        args.env,
        {
            "TWITCH_CLIENT_ID": client_id,
            "TWITCH_CLIENT_SECRET": client_secret,
            "TWITCH_OAUTH_TOKEN": access_token,
            "TWITCH_REFRESH_TOKEN": refresh_token,
        },
    )
    print(f"Wrote fresh credentials to {args.env} (gitignored - never commit it).")

    stale = ".tio.tokens.json"
    if os.path.exists(stale):
        os.remove(stale)
        print(f"Removed stale {stale} (held the revoked pair; twitchio will recreate it at runtime).")

    print("\nNext: test the bot with:  python bot.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
