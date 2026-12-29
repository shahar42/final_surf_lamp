'''
communication between the app
and the database
author: shahar nitzan
'''

import os
import sys
import logging
import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import create_engine, Column, Integer, String, Text, ForeignKey, TIMESTAMP, Float, Boolean, Time
from sqlalchemy.orm import sessionmaker, declarative_base, relationship
from sqlalchemy.exc import IntegrityError
from sqlalchemy.sql import func

# Add parent directory to path to import shared_config
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from shared_config import DEFAULT_BRIGHTNESS, MULTI_SOURCE_LOCATIONS, DEFAULT_LED_THEME, DEFAULT_WIND_THRESHOLD_KNOTS, DEFAULT_WIND_THRESHOLD_MAX_KNOTS, DEFAULT_WAVE_THRESHOLD_M, DEFAULT_WAVE_THRESHOLD_MAX_M, LAMP_ONLINE_THRESHOLD_SECONDS

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# --- Database Setup ---
DATABASE_URL = os.environ.get('DATABASE_URL')

if not DATABASE_URL:
    DB_USER = os.environ.get('DB_USER')
    DB_PASS = os.environ.get('DB_PASS')
    DB_HOST = os.environ.get('DB_HOST')
    DB_PORT = os.environ.get('DB_PORT')
    DB_NAME = os.environ.get('DB_NAME')
    
    if all([DB_USER, DB_PASS, DB_HOST, DB_PORT, DB_NAME]):
        DATABASE_URL = f"postgresql://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    else:
        DATABASE_URL = 'postgresql://user:password@localhost/surfboard_lamp'

try:
    engine = create_engine(
        DATABASE_URL,
        pool_size=10,
        max_overflow=20,
        pool_pre_ping=True,
        pool_recycle=1800,
        echo=False
    )
    logger.info("Database engine created")
except Exception as e:
    logger.error(f"Failed to create database engine: {e}")
    raise

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# --- Models ---

class User(Base):
    __tablename__ = 'users'
    user_id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(255), unique=True, nullable=False)
    password_hash = Column(Text, nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    location = Column(String(255), nullable=False)  
    theme = Column(String(50), nullable=False, default=DEFAULT_LED_THEME)
    preferred_output = Column(String(50), nullable=False)
    sport_type = Column(String(20), nullable=False, default='surfing')
    wave_threshold_m = Column(Float, nullable=True, default=DEFAULT_WAVE_THRESHOLD_M)
    wave_threshold_max_m = Column(Float, nullable=True, default=DEFAULT_WAVE_THRESHOLD_MAX_M)
    wind_threshold_knots = Column(Float, nullable=True, default=DEFAULT_WIND_THRESHOLD_KNOTS)
    wind_threshold_max_knots = Column(Float, nullable=True, default=DEFAULT_WIND_THRESHOLD_MAX_KNOTS)
    is_admin = Column(Boolean, default=False, nullable=False)
    off_time_start = Column(Time, nullable=True)
    off_time_end = Column(Time, nullable=True)
    off_times_enabled = Column(Boolean, default=False, nullable=False)
    quiet_times_enabled = Column(Boolean, default=True, nullable=False)
    brightness_level = Column(Float, default=DEFAULT_BRIGHTNESS, nullable=False)

    arduinos = relationship("Arduino", back_populates="user", cascade="all, delete-orphan")

class PasswordResetToken(Base):
    __tablename__ = 'password_reset_tokens'
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey('users.user_id'), nullable=False)
    token_hash = Column(String(128), unique=True, nullable=False)
    expiration_time = Column(TIMESTAMP, nullable=False)
    created_at = Column(TIMESTAMP, server_default=func.now())
    used_at = Column(TIMESTAMP, nullable=True)
    is_invalidated = Column(Boolean, default=False, nullable=False)
    
    user = relationship("User", backref="reset_tokens")
    
    def is_valid(self):
        from datetime import datetime
        return (self.expiration_time > datetime.utcnow() and
                self.used_at is None and
                not self.is_invalidated)

class ErrorReport(Base):
    __tablename__ = 'error_reports'

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.user_id'), nullable=False)
    username = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False)
    location = Column(String(255), nullable=True)
    arduino_id = Column(String(12), ForeignKey('arduinos.arduino_id'), nullable=True)
    error_description = Column(Text, nullable=False)
    user_agent = Column(Text, nullable=True)
    timestamp = Column(TIMESTAMP, server_default=func.now(), nullable=False)

    user = relationship("User", backref="error_reports")
    arduino = relationship("Arduino", backref="error_reports")

class Broadcast(Base):
    __tablename__ = 'broadcasts'

    broadcast_id = Column(Integer, primary_key=True, autoincrement=True)
    admin_user_id = Column(Integer, ForeignKey('users.user_id'), nullable=False)
    message = Column(Text, nullable=False)
    target_location = Column(String(255), nullable=True)
    created_at = Column(TIMESTAMP, server_default=func.now(), nullable=False)
    expires_at = Column(TIMESTAMP, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    admin = relationship("User", backref="broadcasts")

class BroadcastDismissal(Base):
    __tablename__ = 'broadcast_dismissals'

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.user_id'), nullable=False)
    broadcast_id = Column(Integer, ForeignKey('broadcasts.broadcast_id'), nullable=False)
    dismissed_at = Column(TIMESTAMP, server_default=func.now(), nullable=False)

    user = relationship("User", backref="broadcast_dismissals")
    broadcast = relationship("Broadcast", backref="dismissals")

class Arduino(Base):
    __tablename__ = 'arduinos'
    # The lamp's MAC as 12 lowercase hex digits ("a4cf12345678"), which is
    # what the lamp sends in its request URL and what the user pastes at
    # registration. Legacy pre-MAC lamps keep their decimal ID ("8", "14").
    # See utils/device_id.py; nothing is derived from this value.
    arduino_id = Column(String(12), primary_key=True)
    user_id = Column(Integer, ForeignKey('users.user_id'), nullable=False)
    location = Column(String(255), ForeignKey('locations.location'), nullable=False)
    last_poll_time = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())
    fallback_v2_count = Column(Integer, default=0)
    last_v2_fallback = Column(TIMESTAMP, nullable=True)

    user = relationship("User", back_populates="arduinos")
    location_data = relationship("Location", back_populates="arduinos")

class Location(Base):
    __tablename__ = 'locations'
    location = Column(String(255), primary_key=True)
    wave_api_url = Column(Text, nullable=False)
    wind_api_url = Column(Text, nullable=False)
    wave_height_m = Column(Float, nullable=True)
    wave_period_s = Column(Float, nullable=True)
    wind_speed_mps = Column(Float, nullable=True)
    wind_direction_deg = Column(Integer, nullable=True)
    last_updated = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())
    wave_calculation_method = Column(String(20), nullable=True, default='api')
    consecutive_identical_updates = Column(Integer, default=0)
    last_value_change = Column(TIMESTAMP, server_default=func.now())

    arduinos = relationship("Arduino", back_populates="location_data")

    @property
    def is_fresh(self):
        """True if the processor updated this beach recently enough to show.

        Beaches with no lamps are not updated, so their last readings can be
        months old when someone registers there. A beach used for the first
        time has a current last_updated (column default) but no readings yet.
        """
        never_updated = self.wave_height_m is None and self.wind_speed_mps is None
        if never_updated or not self.last_updated:
            return False
        last_updated = self.last_updated
        if last_updated.tzinfo is None:
            last_updated = last_updated.replace(tzinfo=timezone.utc)
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=LAMP_ONLINE_THRESHOLD_SECONDS)
        return last_updated >= cutoff

    @property
    def data_available(self):
        """True if there are fresh readings to show."""
        return self.is_fresh and bool(self.wave_height_m or self.wind_speed_mps)

class NotificationSubscription(Base):
    __tablename__ = 'notification_subscriptions'

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.user_id'), nullable=False)
    endpoint = Column(Text, unique=True, nullable=False)
    p256dh = Column(String(255), nullable=False)
    auth = Column(String(255), nullable=False)
    created_at = Column(TIMESTAMP, server_default=func.now())

    user = relationship("User", backref="subscriptions")

class RedisHealth(Base):
    __tablename__ = 'redis_health'
    id = Column(Integer, primary_key=True, autoincrement=True)
    service_name = Column(String(100), unique=True, nullable=False)
    last_success_timestamp = Column(TIMESTAMP, server_default=func.now(), nullable=False)
    last_failure_timestamp = Column(TIMESTAMP, nullable=True)
    consecutive_failures = Column(Integer, default=0)
    total_failures_24h = Column(Integer, default=0)
    is_healthy = Column(Boolean, default=True)
    created_at = Column(TIMESTAMP, server_default=func.now())
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())

class ServiceHealthHistory(Base):
    __tablename__ = 'service_health_history'
    id = Column(Integer, primary_key=True, autoincrement=True)
    service_name = Column(String(100), nullable=False)
    service_type = Column(String(50), nullable=False)
    status = Column(String(20), nullable=False)
    latency_ms = Column(Integer, nullable=True)
    error_message = Column(Text, nullable=True)
    timestamp = Column(TIMESTAMP, server_default=func.now(), nullable=False)


# API Configuration
OPENWEATHERMAP_API_KEY = os.environ.get('OPENWEATHERMAP_API_KEY', '')

# ============================================================================
# LOCATION TIMEZONES - Single Source of Truth
# ============================================================================
# Beach timezones dynamically loaded from beaches.py (ONE TRUE TELLING)

def _load_location_timezones():
    """
    Generate timezone mappings from beaches.py (single source of truth).
    Uses beach-specific timezone if provided, defaults to Asia/Jerusalem for Israeli beaches.
    """
    timezones = {}

    # Import beach data and map timezones
    try:
        from locations import get_all_beaches
        for beach in get_all_beaches():
            beach_name = beach["english_name"]
            # Use beach-specific timezone if provided, otherwise default to Asia/Jerusalem
            timezones[beach_name] = beach.get("timezone", "Asia/Jerusalem")
    except ImportError:
        pass  # Will use legacy fallback below

    # Legacy city locations (backward compatibility)
    timezones.update({
        "Hadera, Israel": "Asia/Jerusalem",
        "Tel Aviv, Israel": "Asia/Jerusalem",
        "Ashdod, Israel": "Asia/Jerusalem",
        "Haifa, Israel": "Asia/Jerusalem",
        "Netanya, Israel": "Asia/Jerusalem",
        "Nahariya, Israel": "Asia/Jerusalem",
        "Ashkelon, Israel": "Asia/Jerusalem",
        "Eilat, Israel": "Asia/Jerusalem",
        "San Diego, USA": "America/Los_Angeles",
        "Barcelona, Spain": "Europe/Madrid",
    })

    return timezones

# Load timezones once at module import (cached)
LOCATION_TIMEZONES = _load_location_timezones()

# Scott Meyers DRY Principle: MULTI_SOURCE_LOCATIONS imported from shared_config.py (single source of truth)

def get_active_location_config():
    """Get location configuration - now sourced from shared_config.py"""
    return MULTI_SOURCE_LOCATIONS

def add_user_and_lamp(name, email, password_hash, arduino_id, location, theme, units, sport_type):
    db = SessionLocal()
    try:
        active_config = get_active_location_config()
        if location not in active_config:
            return False, f"Location '{location}' not supported", None

        api_sources = active_config[location]
        location_record = db.query(Location).filter(Location.location == location).first()
        
        if not location_record:
            wave_source = next((s for s in api_sources if s.get('type') == 'wave'), api_sources[0])
            wind_source = next((s for s in api_sources if s.get('type') == 'wind'), api_sources[-1])
            location_record = Location(location=location, wave_api_url=wave_source['url'], wind_api_url=wind_source['url'])
            db.add(location_record)
            db.flush()

        new_user = User(username=name, email=email, password_hash=password_hash, location=location, theme=theme, preferred_output=units, sport_type=sport_type)
        db.add(new_user)
        db.flush()

        new_arduino = Arduino(arduino_id=arduino_id, user_id=new_user.user_id, location=location)
        db.add(new_arduino)
        db.commit()

        return True, "Success", {'user_id': new_user.user_id, 'username': new_user.username, 'email': new_user.email}

    except IntegrityError as e:
        db.rollback()
        error_msg = str(e.orig)
        # Postgres names the constraint, SQLite (tests) names the column
        if 'users_email_key' in error_msg or 'users.email' in error_msg:
            return False, "This email already has an account. Please sign in instead.", None
        if 'arduinos_pkey' in error_msg or 'arduinos.arduino_id' in error_msg:
            return False, "This lamp is already registered to an account.", None
        if 'users_username_key' in error_msg: return False, "Username taken", None
        return False, "Registration failed", None
    except Exception as e:
        db.rollback()
        return False, str(e), None
    finally:
        db.close()

def add_arduino_to_user(user_id, arduino_id, location):
    db = SessionLocal()
    try:
        active_config = get_active_location_config()
        if location not in active_config: return False, "Unsupported location"

        location_record = db.query(Location).filter(Location.location == location).first()
        if not location_record:
            api_sources = active_config[location]
            wave_source = next((s for s in api_sources if s.get('type') == 'wave'), api_sources[0])
            wind_source = next((s for s in api_sources if s.get('type') == 'wind'), api_sources[-1])
            location_record = Location(location=location, wave_api_url=wave_source['url'], wind_api_url=wind_source['url'])
            db.add(location_record)
            db.flush()

        new_arduino = Arduino(arduino_id=arduino_id, user_id=user_id, location=location)
        db.add(new_arduino)
        db.commit()
        return True, "Arduino linked"
    except IntegrityError:
        db.rollback()
        return False, "Arduino ID already registered"
    except Exception as e:
        db.rollback()
        return False, str(e)
    finally:
        db.close()

def get_user_lamp_data(email):
    """
    Get user, their arduinos, and location data.

    Optimized with eager loading to reduce N+1 queries:
    - Before: 3 separate queries (user + arduinos + location)
    - After: 2 queries (user+arduinos joined + location)
    - Savings: ~10ms per dashboard load
    """
    db = SessionLocal()
    try:
        from sqlalchemy.orm import joinedload

        # Eager load arduinos in a single query with JOIN (N+1 fix)
        user = db.query(User) \
            .options(joinedload(User.arduinos)) \
            .filter(User.email == email) \
            .first()

        if not user:
            return None, None, None

        # Location query with caching (5min TTL - updates every 15min)
        from utils.location_cache import get_location_from_db_cached
        location = get_location_from_db_cached(db, user.location)

        # user.arduinos is already loaded from the joined query above
        return user, user.arduinos, location
    finally:
        db.close()

def update_user_location(user_id, new_location):
    db = SessionLocal()
    try:
        active_config = get_active_location_config()
        if new_location not in active_config: return False, "Unsupported location"

        location_record = db.query(Location).filter(Location.location == new_location).first()
        if not location_record:
            api_sources = active_config[new_location]
            wave_source = next((s for s in api_sources if s.get('type') == 'wave'), api_sources[0])
            wind_source = next((s for s in api_sources if s.get('type') == 'wind'), api_sources[-1])
            location_record = Location(location=new_location, wave_api_url=wave_source['url'], wind_api_url=wind_source['url'])
            db.add(location_record)

        user = db.query(User).filter(User.user_id == user_id).first()
        if not user: return False, "User not found"
        user.location = new_location

        # CRITICAL: Also update all user's Arduino locations to match
        arduinos = db.query(Arduino).filter(Arduino.user_id == user_id).all()
        for arduino in arduinos:
            arduino.location = new_location

        db.commit()
        return True, "Location updated"
    except Exception as e:
        db.rollback()
        return False, str(e)
    finally:
        db.close()

def cleanup_expired_password_reset_tokens():
    db = SessionLocal()
    try:
        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=24)
        deleted_count = db.query(PasswordResetToken).filter(
            (PasswordResetToken.created_at < cutoff_time) |
            (PasswordResetToken.used_at.isnot(None)) |
            PasswordResetToken.is_invalidated
        ).delete(synchronize_session=False)
        db.commit()
        return deleted_count
    except Exception:
        db.rollback()
        return 0
    finally:
        db.close()

def update_arduino_heartbeat_batch(arduino_timestamps):
    """Batch update Arduino timestamps from Redis sync.

    Args:
        arduino_timestamps: Dict of {arduino_id: datetime object}
    """
    db = SessionLocal()
    try:
        for arduino_id, timestamp in arduino_timestamps.items():
            arduino = db.query(Arduino).filter(Arduino.arduino_id == arduino_id).first()
            if arduino:
                arduino.last_poll_time = timestamp
        db.commit()
        logger.info(f"Batch updated {len(arduino_timestamps)} Arduino timestamps")
    except Exception as e:
        db.rollback()
        logger.error(f"Batch update failed: {e}")
        raise
    finally:
        db.close()

if __name__ == '__main__':
    try:
        Base.metadata.create_all(bind=engine)
    except Exception as e:
        logger.error(f"Failed to create tables: {e}")
        raise