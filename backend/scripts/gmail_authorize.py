"""Authorise PrepZentra to send email as your Google account through the Gmail API.

Run on your own computer (it opens a browser):

    python scripts/gmail_authorize.py path/to/client_secret.json --railway api,worker
    python scripts/gmail_authorize.py path/to/client_secret.json --env-file .env.gmail

* client_secret.json is the "Desktop app" OAuth client you download from Google Cloud Console.
* The only permission requested is gmail.send: PrepZentra can send mail as you, never read your mailbox.
* The resulting refresh token is never printed. With --railway it goes straight into each Railway service's
  variables (via `railway variable set --stdin`), together with GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET and
  EMAIL_PROVIDER=gmail; with --env-file it is written to a file only you can read.
* --test-to you@example.com sends one test email first, so you know it works before anything is saved.

Uses only the Python standard library (OAuth 2.0 loopback flow with PKCE).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.server
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser
from email.message import EmailMessage

SCOPE = "https://www.googleapis.com/auth/gmail.send"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"


def load_client(path: str) -> tuple[str, str]:
    data = json.load(open(path))
    client = data.get("installed") or data.get("web") or data
    return client["client_id"], client["client_secret"]


def authorise(client_id: str, client_secret: str) -> str:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    result: dict[str, str] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            if query.get("state") == state:
                result.update(query)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            done = "code" in result
            self.wfile.write(("<h2>PrepZentra: " + ("authorised. You can close this tab." if done else
                              "authorisation was not completed.") + "</h2>").encode())

        def log_message(self, *args: object) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_port}/"
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()
    print("Opening your browser to sign in with Google and allow 'Send email on your behalf'.")
    print("If it does not open, visit:\n" + url)
    webbrowser.open(url)
    thread.join(timeout=300)
    server.server_close()
    if "code" not in result:
        sys.exit(f"Authorisation did not complete: {result.get('error', 'timed out')}")

    body = urllib.parse.urlencode({
        "code": result["code"], "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": redirect, "grant_type": "authorization_code", "code_verifier": verifier,
    }).encode()
    tokens = json.load(urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=body)))  # noqa: S310 - fixed https URL
    if "refresh_token" not in tokens:
        sys.exit("Google returned no refresh token. Remove PrepZentra's access at "
                 "https://myaccount.google.com/permissions and run this again.")
    if SCOPE not in tokens.get("scope", ""):
        sys.exit("The gmail.send permission was not granted; run again and tick it.")
    return tokens["refresh_token"]


def send_test(client_id: str, client_secret: str, refresh_token: str, to: str) -> None:
    body = urllib.parse.urlencode({"client_id": client_id, "client_secret": client_secret,
                                   "refresh_token": refresh_token, "grant_type": "refresh_token"}).encode()
    access = json.load(urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=body)))["access_token"]  # noqa: S310
    msg = EmailMessage()
    msg["To"], msg["Subject"] = to, "PrepZentra email test"
    msg.set_content("Gmail API sending works. PrepZentra can now send verification emails and alerts.")
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    req = urllib.request.Request(SEND_URL, data=json.dumps({"raw": raw}).encode(),
                                 headers={"Authorization": f"Bearer {access}", "Content-Type": "application/json"})
    urllib.request.urlopen(req)  # noqa: S310 - fixed https Google endpoint
    print(f"Test email sent to {to}.")


def railway_set(services: list[str], values: dict[str, str]) -> None:
    railway = os.environ.get("RAILWAY") or shutil.which("railway") or os.path.expanduser(
        "~/.railway-cli/node_modules/@railway/cli/bin/railway")
    for service in services:
        for key, value in values.items():
            subprocess.run([railway, "variable", "set", key, "--stdin", "--service", service, "--skip-deploys"],  # noqa: S603
                           input=value.encode(), check=True, stdout=subprocess.DEVNULL)
            print(f"{service}  {key}  ok")
    for service in services:
        subprocess.run([railway, "redeploy", "--service", service, "--yes"],  # noqa: S603 - the Railway CLI
                       check=True, stdout=subprocess.DEVNULL)
        print(f"{service}  redeploying")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("client_secret_json")
    parser.add_argument("--railway", help="comma-separated Railway services to configure, e.g. api,worker")
    parser.add_argument("--env-file", help="write the GMAIL_* settings to this file (mode 600) instead")
    parser.add_argument("--sender", help='EMAIL_FROM to set, e.g. "PrepZentra <you@gmail.com>"')
    parser.add_argument("--test-to", help="send one test email to this address first")
    args = parser.parse_args()
    if not args.railway and not args.env_file:
        parser.error("choose --railway SERVICES or --env-file PATH")

    client_id, client_secret = load_client(args.client_secret_json)
    refresh_token = authorise(client_id, client_secret)
    if args.test_to:
        send_test(client_id, client_secret, refresh_token, args.test_to)

    values = {"EMAIL_PROVIDER": "gmail", "GMAIL_CLIENT_ID": client_id, "GMAIL_CLIENT_SECRET": client_secret,
              "GMAIL_REFRESH_TOKEN": refresh_token}
    if args.sender:
        values["EMAIL_FROM"] = args.sender
    if args.railway:
        railway_set([s.strip() for s in args.railway.split(",") if s.strip()], values)
    else:
        fd = os.open(args.env_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.writelines(f"{k}={v}\n" for k, v in values.items())
        print(f"Saved to {args.env_file} (readable only by you).")
    print("Done. The refresh token was not displayed.")


if __name__ == "__main__":
    main()
