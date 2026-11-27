-- Drop the per-lamp fetch interval. The interval is one constant
-- (shared_config.LAMP_FETCH_INTERVAL_MINUTES, firmware FETCH_INTERVAL) and the
-- firmware never read this value. Run only AFTER the backend without the
-- column in its Arduino model is deployed, or the running app's queries fail.
ALTER TABLE arduinos DROP COLUMN IF EXISTS request_interval_minutes;
