# background_processor.py
"""
Background service for Surf Lamp processing
Fetches surf data from APIs and updates database with current surf conditions.
"""

import os
import sys
import signal
import time
import logging
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from sqlalchemy import create_engine
from dotenv import load_dotenv

# Import from refactored modules
from lamp_repository import (
    test_database_connection,
    get_arduinos_for_location,
    update_processor_heartbeat
)
from log_redaction import RedactingFormatter
from location_updater import update_location
import sys
sys.path.append(os.path.join(os.path.dirname(__file__), '..'))
from shared_config import (
    PROCESSOR_UPDATE_INTERVAL_SECONDS,
)

load_dotenv()

# Configure logging (the formatter masks API keys)
_log_handlers = [
    RotatingFileHandler('lamp_processor.log', maxBytes=5*1024*1024, backupCount=1),
    logging.StreamHandler()
]
for _handler in _log_handlers:
    _handler.setFormatter(RedactingFormatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
logging.basicConfig(level=logging.INFO, handlers=_log_handlers)
logger = logging.getLogger(__name__)

# Database connection
DATABASE_URL = os.environ.get('DATABASE_URL')
if not DATABASE_URL:
    logger.error("DATABASE_URL environment variable not set!")
    exit(1)

try:
    # For Supabase, explicitly require SSL
    connect_args = {}
    if "supabase.com" in DATABASE_URL:
        connect_args["sslmode"] = "require"

    engine = create_engine(
        DATABASE_URL,
        connect_args=connect_args,
        pool_size=5,            
        max_overflow=5,         
        pool_pre_ping=True,     
        pool_recycle=1800,      
        echo=False              
    )
    logger.info("Database engine created")
except Exception as e:
    logger.error(f"Failed to create database engine: {e}")
    exit(1)


def cleanup_handler(sig, frame):
    """Signal handler for graceful shutdown"""
    logger.info(f"🛑 Received signal {sig}, shutting down...")
    engine.dispose()
    sys.exit(0)

# Register signal handlers
signal.signal(signal.SIGTERM, cleanup_handler)
signal.signal(signal.SIGINT, cleanup_handler)


def process_all_lamps():
    """Main processing function - Location-based processing"""
    logger.info("🚀 Starting processing cycle")
    start_time = time.time()

    try:
        if not test_database_connection(engine):
            logger.error("❌ Database connection failed")
            return False

        # Get all locations with active arduinos (optimized for 10K+ scale)
        from lamp_repository import get_active_locations
        active_locations = get_active_locations(engine)

        if not active_locations:
            logger.error("❌ No active locations found")
            return False

        logger.info(f"📊 Processing {len(active_locations)} locations...")

        total_arduinos_updated = 0
        total_api_calls = 0

        for location in active_locations:
            logger.info(f"Processing Location: {location}")

            arduinos = get_arduinos_for_location(engine, location)
            if not arduinos:
                logger.warning(f"⚠️  No arduinos found for location: {location}")
                continue

            total_api_calls += 2
            location_updated = update_location(engine, location)

            if location_updated:
                total_arduinos_updated += len(arduinos)
                logger.info(f"✅ Location updated successfully - {len(arduinos)} arduinos updated")
            else:
                logger.error(f"❌ Failed to update location {location}")

        duration = round(time.time() - start_time, 2)
        logger.info(f"Cycle completed in {duration}s. Updated {total_arduinos_updated} arduinos.")
        return True

    except Exception as e:
        duration = round(time.time() - start_time, 2)
        logger.error(f"💥 Critical error in processing cycle: {e}")
        return False


def sync_redis_to_database():
    """Sync Arduino timestamps from Redis to Database (every 5 minutes)."""
    sys.path.append(os.path.join(os.path.dirname(__file__), '..', 'web_and_database'))

    try:
        from redis_manager import get_redis_client, record_redis_health
        redis = get_redis_client()

        if not redis:
            logger.warning("Redis unavailable for sync task")
            return False

        # Fetch all Arduino timestamps from Redis
        redis_timestamps = redis.hgetall('arduino:last_seen')

        if not redis_timestamps:
            logger.info("No Redis timestamps to sync")
            return True

        # Convert string timestamps to datetime objects. Identifiers are
        # validated here (they originate from lamp request URLs) so only
        # well-formed IDs reach the query below.
        from utils.device_id import InvalidDeviceIdentifier, normalize_device_id

        arduino_timestamps = {}
        for arduino_id_str, timestamp_str in redis_timestamps.items():
            try:
                arduino_id = normalize_device_id(arduino_id_str)
                timestamp = datetime.fromtimestamp(float(timestamp_str), timezone.utc)
                arduino_timestamps[arduino_id] = timestamp
            except (InvalidDeviceIdentifier, ValueError, TypeError) as e:
                logger.warning(f"Invalid heartbeat entry for Arduino {arduino_id_str}: {e}")

        if not arduino_timestamps:
            logger.info("No valid timestamps to sync")
            return True

        # Batch update database using bulk UPDATE.
        # Uses the module-level engine like every other processor DB call.
        # (This used to import a SessionLocal from lamp_repository that was
        # never defined there; the ImportError was swallowed by the outer
        # except, so heartbeats never reached arduinos.last_poll_time.)
        from sqlalchemy import text

        sys.path.append(os.path.join(os.path.dirname(__file__), '..'))
        from shared_config import REDIS_SYNC_BATCH_SIZE

        db = engine.connect()
        try:
            total_updated = 0

            # Process in batches to prevent memory issues with 10K+ Arduinos
            arduino_items = list(arduino_timestamps.items())
            batch_size = REDIS_SYNC_BATCH_SIZE

            for i in range(0, len(arduino_items), batch_size):
                batch = arduino_items[i:i + batch_size]

                # Build the VALUES clause with BOUND PARAMETERS, never string
                # interpolation: arduino_id is now a text identifier that came
                # from a lamp's request URL, so interpolating it would be an
                # injection vector. Explicit casts let Postgres type the
                # parameters inside a VALUES list.
                params = {}
                tuples = []
                for n, (arduino_id, timestamp) in enumerate(batch):
                    params[f"id{n}"] = arduino_id
                    params[f"ts{n}"] = timestamp
                    tuples.append(f"(CAST(:id{n} AS text), CAST(:ts{n} AS timestamptz))")

                if not tuples:
                    continue

                values_clause = ', '.join(tuples)

                # Single UPDATE query for entire batch
                # Only updates if new timestamp is newer than existing
                query = text(f"""
                    UPDATE arduinos AS a
                    SET last_poll_time = v.ts
                    FROM (VALUES {values_clause}) AS v(id, ts)
                    WHERE a.arduino_id = v.id
                      AND (a.last_poll_time IS NULL OR v.ts > a.last_poll_time)
                """)

                result = db.execute(query, params)
                total_updated += result.rowcount
                db.commit()

                logger.debug(f"Batch {i//batch_size + 1}: Updated {result.rowcount}/{len(batch)} Arduinos")

            logger.info(f"✅ Synced {total_updated}/{len(arduino_timestamps)} Arduino timestamps to DB in {(len(arduino_items) + batch_size - 1) // batch_size} batches")
            record_redis_health('background-processor', success=True)
            return True

        except Exception as e:
            db.rollback()
            logger.error(f"❌ Batch sync failed: {e}")
            record_redis_health('background-processor', success=False, error_message=str(e))
            return False
        finally:
            db.close()

    except Exception as e:
        logger.error(f"❌ Redis sync failed: {e}")
        try:
            from redis_manager import record_redis_health
            record_redis_health('background-processor', success=False, error_message=str(e))
        except:
            pass
        return False


def main():
    """Main entry point"""
    logger.info("Starting Background Processor...")

    test_mode = os.environ.get('TEST_MODE', 'false').lower() == 'true'

    if test_mode:
        logger.info("TEST MODE: Running once")
        success = process_all_lamps()
        exit(0 if success else 1)

    else:
        logger.info(f"PRODUCTION MODE: Running every {PROCESSOR_UPDATE_INTERVAL_SECONDS // 60} minutes")

        # WATCHDOG TEST: Simulate hang if env var is set
        simulate_hang = os.environ.get('SIMULATE_HANG', 'false').lower() == 'true'
        if simulate_hang:
            logger.warning("🧪 WATCHDOG TEST MODE: Will hang after first cycle")

        try:
            # Run once immediately
            process_all_lamps()

            # HANG BOMB: Simulate a deadlock/infinite loop for watchdog testing
            if simulate_hang:
                logger.error("💣 SIMULATING HANG: Entering infinite loop (process alive, heartbeat frozen)")
                logger.error("💣 Watchdog should detect this and restart the service in ~9 minutes")
                while True:
                    time.sleep(3600)  # Sleep forever, simulating a hung process

            import schedule
            schedule.every(PROCESSOR_UPDATE_INTERVAL_SECONDS).seconds.do(process_all_lamps)

            heartbeat_counter = 0
            while True:
                schedule.run_pending()
                time.sleep(60)

                # Heartbeat every minute - write to database (Watchdog pattern)
                heartbeat_counter += 1
                update_processor_heartbeat(engine)
                if heartbeat_counter % 5 == 0:
                    logger.info(f"💓 Heartbeat: Process alive, waiting for next cycle...")
                    # Redis-to-DB sync every 5 minutes
                    logger.info("⏰ Running Redis-to-Database sync task")
                    sync_redis_to_database()

        finally:
            logger.info("Cleaning up database connections...")
            engine.dispose()


if __name__ == "__main__":
    main()