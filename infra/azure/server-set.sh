#!/usr/bin/env bash
# Runs ON the Azure server, as root: saves one setting and restarts the app. The value comes from standard input and is
# never printed. A setting the app refuses is undone. Used by: azure.sh set NAME
set -euo pipefail
umask 077
NAME="${1:?setting name}"
FILE="${CONF:-/etc/prepzentra}/app.env"
case "$NAME" in
  ANTHROPIC_API_KEY | ANTHROPIC_MODEL | OPENAI_API_KEY | OPENAI_MODEL | GEMINI_API_KEY | GEMINI_MODEL | GROQ_API_KEY | GROQ_MODEL) ;;
  AI_ENABLED | AI_PROVIDER | AI_PROVIDER_ORDER | AI_DAILY_REQUEST_QUOTA | AGENTS_ENABLED | AGENT_DAILY_COST_LIMIT_USD | PAYSTACK_SECRET_KEY | FINANCE_ALERT_EMAIL) ;;
  EMAIL_PROVIDER | EMAIL_FROM | EMAIL_API_URL | EMAIL_API_KEY | SMTP_* | GMAIL_* | SELLER_* | SMS_PROVIDER | TERMII_*) ;;
  GOOGLE_SIGNIN_CLIENT_ID | GOOGLE_SIGNIN_CLIENT_SECRET | GOOGLE_SIGNIN_REDIRECT_URI) ;;
  GOOGLE_*) echo "The Google settings are GOOGLE_SIGNIN_CLIENT_ID, GOOGLE_SIGNIN_CLIENT_SECRET and GOOGLE_SIGNIN_REDIRECT_URI."; exit 1 ;;
  *) echo "$NAME cannot be changed here."; exit 1 ;;  # above all the encryption key: changing it makes saved data unreadable
esac
[[ "$NAME" =~ ^[A-Z0-9_]+$ ]] || { echo "That is not a setting name."; exit 1; }
VALUE="$(cat)"
[ -n "$VALUE" ] || { echo "Nothing was entered, so nothing changed."; exit 1; }
case "$VALUE" in *"'"* | *$'\n'* | *$'\r'*) echo "The value has a character that is not allowed. Nothing changed."; exit 1 ;; esac
if [ "$NAME" = PAYSTACK_SECRET_KEY ]; then
  case "$VALUE" in sk_test_*) ;; *) echo "This is a test site, so only a test key (sk_test_...) is accepted."; exit 1 ;; esac
fi

[ -f "$FILE" ] || { echo "PrepZentra is not installed yet. Run: azure.sh deploy"; exit 1; }
cp -p "$FILE" "$FILE.before"
{ grep -v "^$NAME=" "$FILE.before"; printf "%s='%s'\n" "$NAME" "$VALUE"; } > "$FILE"
[ -z "${ONLY_SAVE:-}" ] || exit 0
cd "$(dirname "$0")"
if ! docker compose run --rm --no-deps -T api python -m app.cli check-config < /dev/null; then
  mv "$FILE.before" "$FILE"; echo "The app refused that value, so it was undone."; exit 1
fi
rm -f "$FILE.before"
docker compose up -d --wait api worker
echo "$NAME is saved, and PrepZentra has restarted."
