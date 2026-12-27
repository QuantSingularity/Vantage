#!/bin/sh
# Alertmanager does not expand environment variables, so render the config first.
set -eu

template="${TEMPLATE:-/etc/alertmanager/alertmanager.yml.tmpl}"
output="${OUTPUT:-/tmp/alertmanager.yml}"

# Escape for a double quoted YAML string, then for a sed replacement.
escape() {
  printf '%s' "$1" \
    | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' \
    | sed -e 's/[\\&|]/\\&/g'
}

email_filter='/^#email/d'
if [ -n "${ALERT_EMAIL:-}" ] && [ -n "${SMTP_PASSWORD:-}" ]; then
  email_filter='s/^#email//'
else
  echo "Email alerts disabled: set ALERT_EMAIL and SMTP_PASSWORD to enable" >&2
fi

if [ -z "${SLACK_WEBHOOK_URL:-}" ]; then
  echo "SLACK_WEBHOOK_URL is not set: Slack notifications will not be delivered" >&2
fi

umask 077
sed -e "$email_filter" "$template" | sed \
  -e "s|__SLACK_WEBHOOK_URL__|$(escape "${SLACK_WEBHOOK_URL:-http://localhost:9/unset}")|g" \
  -e "s|__ALERT_EMAIL__|$(escape "${ALERT_EMAIL:-}")|g" \
  -e "s|__SMTP_FROM__|$(escape "${SMTP_FROM:-vantage-alerts@example.com}")|g" \
  -e "s|__SMTP_SMARTHOST__|$(escape "${SMTP_SMARTHOST:-smtp.gmail.com:587}")|g" \
  -e "s|__SMTP_PASSWORD__|$(escape "${SMTP_PASSWORD:-}")|g" \
  > "$output"

if [ "${RENDER_ONLY:-}" = "1" ]; then
  exit 0
fi

exec /bin/alertmanager --config.file="$output" --storage.path=/alertmanager "$@"
