# Backlog

One line per item: what, why, and when it becomes worth doing.
Detailed plans live in their own file in this folder and are linked here.

## Do soon

- **Reflash Harel's old lamp** (`legacy_poc_lamp`, env `esp32_wroom32`) so it gets the WiFi portal-retry fix before handover.
- **Processor watchdog is suspended on Render** (`processor-watchdog-monitor`) — nothing restarts the processor if it hangs. To revive: set its `DATABASE_URL` to the new password, then Resume. Or delete the service if it's not wanted.
- **Pin the processor's other dependencies** — `surf-lamp-processor/requirements.txt` still has open ranges (`psycopg2-binary>=`, `pytz>=`, `redis>=`). An open `sqlalchemy>=` broke the first fresh build in months (2026-12-12, fixed in fa4a219); pin exact versions like `web_and_database/requirements.txt` does.

## When scale demands it

- **Random fetch timing on lamps** (firmware, `~/ocean_pulse`) — lamps use a fixed 13-min interval, so a mass power/router outage keeps them fetching in sync. Plan: re-pick `13 min ± 90 s` with `esp_random()` after every fetch, plus a random 0–60 s wait before the fetch after WiFi reconnects; make the status page's `time_until_next_fetch_ms` use the chosen interval. Not needed at ~200 lamps spread across Israel; revisit at ~1000+ lamps or many lamps on one network/area.
- **Make gevent workers real** (`psycogreen`) — `web_and_database/gunicorn.conf.py` runs 4 gevent workers, but psycopg2 is not patched, so each DB query blocks its whole worker (effectively 4 single-request workers). Fine at ~200 lamps; needed before relying on gevent concurrency. When added, keep `workers × (pool_size + max_overflow)` within the Supabase pooler's client limit. Same root: Render logs `MonkeyPatchWarning` (ssl patched after import) because gevent patches only when gunicorn starts a worker, after `preload_app` already imported the app.
- **Per-location wind fetching** — the processor fetches wind once from Sdot Yam for all locations (marked TEMPORARY in `surf-lamp-processor/background_processor.py`). Revert when locations outside Israel go active.
- **MQTT instead of HTTP polling** — see [mqtt_migration.md](mqtt_migration.md).
- **HTTP + OTA updates** — see [PLAN_HTTP_DOWNGRADE_OTA.md](PLAN_HTTP_DOWNGRADE_OTA.md).

## Nice to have

- **DB fallback for the "last seen" time on v2/v3** — those endpoints only write it to Redis; if Redis is down, lamps keep working but show offline. `update_arduino_timestamp` in `blueprints/api_arduino.py` already has a throttled DB fallback that could be reused.
- **Local VAPID key mismatch** — `web_and_database/vapid_private_key.pem` (local, gitignored) does not pair with the live `VAPID_PUBLIC_KEY` in `blueprints/notifications.py`, so local push-notification tests would be rejected. Production uses the `VAPID_PRIVATE_KEY` env var on Render.
- **ESP32-C3 build** — FastLED fails to link on C3; pin an older FastLED if a C3 board is ever used.
