# Rakuten Price Tracker

Rakuten Price Tracker is a small personal CLI tool for tracking prices of selected Rakuten Ichiba items.

The tool stores Rakuten item URLs and target prices, periodically checks current item information through the official Rakuten Ichiba Item Search API, saves price history locally, and sends a notification to the owner when an item price is at or below the configured target price.

## Purpose

This project is intended for personal use. It is designed to help the owner monitor a small number of Rakuten Ichiba items that they are interested in purchasing.

The tool:

- Uses the official Rakuten Web Service API.
- Tracks only item URLs manually registered by the owner.
- Saves price snapshots in a local SQLite database.
- Sends notifications only to the owner through a configured webhook.
- Runs at a modest schedule such as 09:00 and 21:00 JST.

The tool does not:

- Scrape logged-in Rakuten pages.
- Use or store a Rakuten account password.
- Access purchase history or private Rakuten account data.
- Automatically synchronize Rakuten favorites.
- Publish collected product information to the public.
- Represent itself as an official Rakuten service.

## Data Usage

This application uses product information returned by the Rakuten Ichiba Item Search API, including item name, item URL, item price, availability, postage flag, point rate, shop name, and shop code.

The data is used only for local price tracking and owner notifications. The local database is not intended to be shared publicly.

## Requirements

- Python 3.12 or later
- Rakuten Web Service App ID
- Rakuten Web Service Access Key
- Optional webhook URL for notifications

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cp .env.example .env
```

Edit `.env` and set the credentials issued from Rakuten Web Service:

```bash
RAKUTEN_APPLICATION_ID=your_app_id
RAKUTEN_ACCESS_KEY=your_access_key
```

For notifications, set a webhook URL:

```bash
NOTIFICATION_WEBHOOK_URL=https://example.com/webhook
```

Do not commit `.env`. It is intentionally ignored by Git.

## Commands

Initialize the SQLite database:

```bash
python -m rakuten_tracker init-db
```

Add a Rakuten Ichiba item:

```bash
python -m rakuten_tracker add \
  --url "https://item.rakuten.co.jp/example-shop/example-item/" \
  --target-price 4980 \
  --name "Sample item"
```

List tracked items:

```bash
python -m rakuten_tracker list
```

Check prices manually:

```bash
python -m rakuten_tracker check
```

Disable an item without deleting its history:

```bash
python -m rakuten_tracker disable --id 1
```

## Configuration

Settings are loaded from environment variables or `.env`.

- `RAKUTEN_TRACKER_DB_PATH`: SQLite database path.
- `RAKUTEN_TRACKER_LOCK_FILE`: Lock file used to prevent duplicate `check` jobs.
- `RAKUTEN_TRACKER_LOG_LEVEL`: Logging level.
- `RAKUTEN_TRACKER_LOG_FILE`: Log file path.
- `RAKUTEN_APPLICATION_ID`: Rakuten Web Service App ID.
- `RAKUTEN_ACCESS_KEY`: Rakuten Web Service Access Key.
- `RAKUTEN_AFFILIATE_ID`: Optional Rakuten Affiliate ID.
- `RAKUTEN_API_TIMEOUT_SECONDS`: API request timeout in seconds.
- `RAKUTEN_API_FORCE_IPV4`: Set to `true` when Rakuten Web Service IP restrictions allow only the IPv4 address of the execution environment.
- `RAKUTEN_CHECK_RETRY_ATTEMPTS`: Number of item-level API attempts, including the first attempt.
- `RAKUTEN_CHECK_RETRY_BASE_DELAY_SECONDS`: Initial exponential backoff delay in seconds.
- `NOTIFICATION_WEBHOOK_URL`: Optional notification webhook URL.
- `NOTIFICATION_EMAIL_TO`: Optional email address for price alerts.
- `SMTP_HOST`: SMTP server host for email notifications.
- `SMTP_PORT`: SMTP server port.
- `SMTP_USERNAME`: SMTP login username.
- `SMTP_PASSWORD`: SMTP login password or app password.
- `SMTP_FROM`: Sender email address.
- `SMTP_USE_TLS`: Enable STARTTLS. Defaults to `true`.
- `SMTP_USE_SSL`: Enable SMTP over SSL. Defaults to `false`.

## Scheduled Operation

Example cron entry for running at 09:00 and 21:00 every day:

```cron
0 9,21 * * * cd /path/to/project && /path/to/venv/bin/rakuten-tracker check
```

The intended schedule is based on JST, `Asia/Tokyo`. If the server or cron environment uses another timezone, configure the server timezone or convert the schedule accordingly.

`check` uses `RAKUTEN_TRACKER_LOCK_FILE` to avoid duplicate jobs. If a previous job is still running, the next job exits without starting another price check.

API requests are retried per item with exponential backoff. If an item still fails after the configured attempts, the error is logged and processing continues for the remaining items. Credential and authentication errors abort the job.

## Notifications

When `NOTIFICATION_WEBHOOK_URL` is configured, `check` sends a JSON webhook notification if:

```text
current_price <= target_price
```

To avoid repeated alerts, the same item at the same price is not notified again within 24 hours. If no webhook is configured, price history is still saved and notification sending is skipped.

Email notifications can also be enabled with SMTP:

```bash
NOTIFICATION_EMAIL_TO=your-address@example.com
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your-address@example.com
SMTP_PASSWORD=your-app-password
SMTP_FROM=your-address@example.com
SMTP_USE_TLS=true
SMTP_USE_SSL=false
```

For Gmail, use an app password instead of your normal Google account password. If both webhook and email settings are configured, alerts are sent to both destinations.

## Operational Logs

By default, logs are written to `logs/rakuten_tracker.log`.

```bash
tail -f logs/rakuten_tracker.log
grep -i "failed\\|retry\\|skipped" logs/rakuten_tracker.log
```

## Development

```bash
pytest
```

The test suite is written with `unittest`, so it can also be run without installing pytest:

```bash
PYTHONPATH=src python -m unittest discover -s tests
```

## Notes for Rakuten Web Service App Registration

For the application URL field, use the public repository URL or a public project description page for this tool. Do not use a Rakuten item page URL as the application URL.

Suggested purpose:

```text
This is a personal price tracking CLI tool for selected Rakuten Ichiba items. It uses the official Rakuten Ichiba Item Search API to periodically retrieve current item prices for manually registered item URLs. When an item price is at or below a configured target price, the tool sends a notification to the owner. It does not scrape logged-in pages, does not use Rakuten account passwords, and does not publish collected product information publicly.
```
