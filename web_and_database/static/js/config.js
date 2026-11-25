/**
 * Dashboard Configuration
 * Centralized configuration for all magic numbers and constants
 */

const METERS_TO_FEET = 3.28084;

const DashboardConfig = {
    // LED Hardware Configuration
    LED: {
        NUM_LEDS_CENTER: 20,    // Wind speed strip (center)
        NUM_LEDS_RIGHT: 15,     // Wave height strip (right)
        NUM_LEDS_LEFT: 15,      // Wave period strip (left)
        LED_RADIUS: 8,          // Pixel radius for each LED circle

        // LED strip indices (Arduino matches)
        CENTER_UNUSED_LED: 0,           // Bottom LED on center strip (always off)
        CENTER_WIND_DIRECTION_LED: 19,  // Top LED on center strip (wind direction color)
        CENTER_WIND_SPEED_START: 1,     // First wind speed bar LED
        CENTER_WIND_SPEED_END: 18       // Last wind speed bar LED
    },

    // Update Intervals (milliseconds)
    INTERVALS: {
        LAMP_DATA_UPDATE: 780000,   // 13 minutes - matches Arduino poll rate
        BLINK_ANIMATION: 800,       // 0.8 seconds - threshold blink rate
        BROADCAST_CHECK: 300000,    // 5 minutes - check for admin broadcasts
        STATUS_MESSAGE_CLEAR: 3000  // 3 seconds - auto-clear success messages
    },

    // UI Timing
    TIMING: {
        MODAL_AUTO_CLOSE: 2000,         // 2 seconds - success modal auto-close
        STATUS_MESSAGE_DISPLAY: 3000,   // 3 seconds - status message duration
        ANIMATION_DURATION: 300         // 0.3 seconds - slide-in animations
    },

    // API Endpoints
    API: {
        UPDATE_LOCATION: '/update-location',
        UPDATE_THRESHOLD: '/update-threshold',
        UPDATE_WIND_THRESHOLD: '/update-wind-threshold',
        UPDATE_BRIGHTNESS: '/update-brightness',
        UPDATE_UNIT_PREFERENCE: '/update-unit-preference',
        UPDATE_OFF_TIMES: '/update-off-times',
        TOGGLE_QUIET_HOURS: '/toggle-quiet-hours',
        REPORT_ERROR: '/report-error',
        CHAT: '/api/chat',
        CHAT_STATUS: '/api/chat/status',
        BROADCASTS: '/api/broadcasts',
        ARDUINO_DATA: '/api/arduino/{id}/data'
    },

    // Canvas Drawing
    CANVAS: {
        WIDTH: 350,
        HEIGHT: 550,
        LED_VERTICAL_SPACING: 26,       // Pixels between LED rows
        SURFBOARD_BOTTOM_MARGIN: 30,    // Pixels from canvas bottom

        // Surfboard shape proportions
        SHAPE: {
            TAIL_WIDTH_START: 30,       // Narrowest point (bottom)
            TAIL_WIDTH_END: 60,         // After tail taper
            BODY_LOWER_WIDTH: 85,       // Lower body width
            BODY_MID_WIDTH: 85,         // Mid body (widest point)
            NOSE_WIDTH_START: 50,       // Before nose taper
            NOSE_WIDTH_END: 0           // Nose tip (pointed)
        }
    },

    // Wind Direction Colors (degrees → RGB)
    WIND_DIRECTION_COLORS: {
        0: [0, 255, 0],      // North - Green
        45: [128, 255, 0],   // Northeast - Yellow-Green
        90: [255, 255, 0],   // East - Yellow
        135: [255, 128, 0],  // Southeast - Orange
        180: [255, 0, 0],    // South - Red
        225: [128, 0, 255],  // Southwest - Purple
        270: [0, 0, 255],    // West - Blue
        315: [0, 255, 255]   // Northwest - Cyan
    },

    // Color Themes: RGB per strip, derived from shared_config.LED_THEMES (see led-themes.js)
    COLOR_THEMES: Object.fromEntries(
        Object.keys(LedThemes.all).map(id => [id, LedThemes.rgb(id)])
    ),

    // Form Validation Limits
    // Threshold slider limits come from config.THRESHOLD_LIMITS (partials/shared_config_script.html);
    // feet are derived from meters and rounded to whole feet for the slider.
    LIMITS: {
        WAVE_THRESHOLD_MIN_METERS: window.THRESHOLD_LIMITS.WAVE_MIN,
        WAVE_THRESHOLD_MAX_METERS: window.THRESHOLD_LIMITS.WAVE_MAX,
        WAVE_THRESHOLD_MIN_FEET: Math.round(window.THRESHOLD_LIMITS.WAVE_MIN * METERS_TO_FEET),
        WAVE_THRESHOLD_MAX_FEET: Math.round(window.THRESHOLD_LIMITS.WAVE_MAX * METERS_TO_FEET),

        WIND_THRESHOLD_MIN_KNOTS: window.THRESHOLD_LIMITS.WIND_MIN,
        WIND_THRESHOLD_MAX_KNOTS: window.THRESHOLD_LIMITS.WIND_MAX,

        ERROR_DESCRIPTION_MAX_LENGTH: 1000,
        CHAT_MESSAGE_MAX_LENGTH: 500
    },

    // Unit Conversions
    CONVERSIONS: {
        METERS_TO_FEET: METERS_TO_FEET,
        KNOTS_TO_MPH: 1.15078,
        KNOTS_TO_MPS: 0.514444,     // 1 knot = 0.514444 m/s
        MPS_TO_MPH: 2.237           // 1 m/s = 2.237 mph
    },

    // LED Calculation Formulas (matching Arduino exactly)
    FORMULAS: {
        // Wave height: waveHeight_cm / 25 + 1
        WAVE_HEIGHT_DIVISOR: 25,
        WAVE_HEIGHT_OFFSET: 1,

        // Wind speed: windSpeed * 18.0 / 13.0
        WIND_SPEED_MULTIPLIER: 18.0,
        WIND_SPEED_DIVISOR: 13.0
    },

    // Visual Calibration Values (The "Enum")
    CALIBRATION: {
        STRIPS: {
            TOP_Y: 146,
            BOTTOM_Y: 440,
            LEFT_OFFSET_X: 31,
            RIGHT_OFFSET_X: 30,
            WIDTH: 6
        },
        LAYOUT: {
            LAMP_SCALE: 1.15,
            ARROW_TOP_Y: 82,     // px
            ARROW_SIZE: 63,      // px
            LEGEND_MARGIN_TOP: 30, // px
            LEGEND_SPREAD: 22    // px (padding left/right)
        },
        STYLE: {
            GLOW_OPACITY: 0.65,      // 0.0 to 1.0
            GLOW_BLUR: 6,           // px
            INNER_SHINE_ALPHA: 0.4, // 0.0 to 1.0
            STRIP_OPACITY: 0.75,     // 0.0 to 1.0
            GROOVE_SHADOW_OPACITY: 0.75 // 0.0 to 1.0 (Darkness of the wood cut)
        },
        STRIP_LABELS: {
            FONT_SIZE: 12,       // px
            TOP_Y: 448,          // px from top
            LEFT_LABEL_X: 140,   // px from left (P - Period)
            CENTER_LABEL_X: 169, // px from left (W - Wind)
            RIGHT_LABEL_X: 201   // px from left (H - Height)
        }
    }
};

// Make config available globally
if (typeof module !== 'undefined' && module.exports) {
    module.exports = DashboardConfig;
}
