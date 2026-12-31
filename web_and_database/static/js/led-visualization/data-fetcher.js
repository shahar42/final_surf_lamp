/**
 * LED Data Fetcher
 * Handles fetching lamp data and updating LED visualization
 */

const LEDDataFetcher = {
    // State
    canvas: null,
    ctx: null,
    arduinoId: null,
    currentTheme: 'ocean_breeze',
    fetchInterval: null,
    lampImage: null,
    imageLoaded: false,
    animationFrameId: null,
    time: 0,
    cachedData: null, // Store data for animation loop
    fillLevel: 0, // 0 = strips empty, 1 = strips at their real level
    draining: false,

    /**
     * Initialize LED data fetcher
     * @param {string} arduinoId - Lamp identifier (its MAC, or a legacy number)
     * @param {string} themeName - Current theme name
     */
    init: function(arduinoId, themeName) {
        this.arduinoId = arduinoId;
        this.currentTheme = themeName || 'ocean_breeze';

        // Get canvas and context
        this.canvas = document.getElementById('surfboardCanvas');
        if (!this.canvas) {
            console.error('Canvas element not found');
            return;
        }

        this.ctx = this.canvas.getContext('2d');

        // Apply canvas styling
        this.canvas.classList.add('led-strip-canvas');

        // Load the surfboard image
        this.lampImage = new Image();
        this.lampImage.src = '/static/annimaiton_lamp.png'; // Note: User provided filename typo
        this.lampImage.onload = () => {
            this.imageLoaded = true;
            // Force a redraw once loaded if we have data
            if (this.cachedData) {
                this.updateLEDVisualization(this.cachedData);
            }
        };

        // Initial fetch
        this.fetchLampData();

        // Start update interval (13 minutes)
        this.fetchInterval = setInterval(
            () => this.fetchLampData(),
            DashboardConfig.INTERVALS.LAMP_DATA_UPDATE
        );

        // Start Animation Loop (for liquid effects)
        this.animate();
    },

    /**
     * Empty the strips while waiting for another beach, or let them refill.
     */
    setDraining: function(draining) {
        this.draining = draining;
    },

    /**
     * Glide the strips one frame toward empty or full.
     */
    stepFillLevel: function() {
        const target = this.draining ? 0 : 1;
        const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        this.fillLevel = reducedMotion ? 1 : this.fillLevel + (target - this.fillLevel) * 0.05;
    },

    /**
     * Animation Loop
     */
    animate: function() {
        this.time += 0.05; // Increment time for wave physics
        
        if (this.cachedData) {
            this.stepFillLevel();
            this.updateLEDVisualization(this.cachedData);
        } else if (this.imageLoaded) {
            // If no data yet but image loaded, just draw the board
            LEDVisualizationCore.drawSurfboard(
                this.ctx, this.canvas, 
                0, 0, 0, 
                ThemeManager.getTheme(this.currentTheme), 
                null, 
                this.lampImage, 
                this.time
            );
        }

        this.animationFrameId = requestAnimationFrame(() => this.animate());
    },

    /**
     * How full each strip is on the real lamp (0.0-1.0), lit LEDs / strip length.
     * Mirrors the firmware's LedMappingConfig (Config.h) step for step, using the
     * scale in shared_config.LAMP_DISPLAY_SCALE.
     */
    lampStripFills: function(data) {
        const scale = window.LAMP_DISPLAY_SCALE;
        const leds = scale.leds_per_strip;
        const clamp = (n) => Math.min(Math.max(n, 0), leds);
        // A non-zero reading always lights at least one LED (wind and period only).
        const atLeastOne = (count, value) => (value > 0 && count === 0) ? 1 : count;

        // Wave: integer cm per LED, rounded to the nearest LED.
        const cmPerLed = Math.floor(scale.wave_max_m * 100 / leds);
        const waveLeds = clamp(Math.floor((data.wave_height_cm + Math.floor(cmPerLed / 2)) / cmPerLed));

        // Wind: strip full at wind_max_knots.
        const windMaxMps = scale.wind_max_knots / window.MPS_TO_KNOTS;
        const windLeds = atLeastOne(clamp(Math.floor(data.wind_speed_mps * leds / windMaxMps)), data.wind_speed_mps);

        // Period: 1 LED per second.
        const periodLeds = atLeastOne(clamp(Math.floor(data.wave_period_s)), data.wave_period_s);

        return { waveFill: waveLeds / leds, windFill: windLeds / leds, periodFill: periodLeds / leds };
    },

    /**
     * Update LED visualization from lamp data
     * @param {object} data - Lamp data object with wave/wind conditions
     */
    updateLEDVisualization: function(data) {
        this.cachedData = data; // Cache for animation loop
        const theme = ThemeManager.getTheme(this.currentTheme);

        const { waveFill, windFill, periodFill } = this.lampStripFills(data);

        // Get wind direction color for nose LED
        const windDirColor = ThemeManager.getWindDirectionColor(data.wind_direction_deg);

        // Draw surfboard with Liquid Data
        LEDVisualizationCore.drawSurfboard(
            this.ctx,
            this.canvas,
            periodFill * this.fillLevel,
            windFill * this.fillLevel,
            waveFill * this.fillLevel,
            theme,
            windDirColor,
            this.imageLoaded ? this.lampImage : null,
            this.time
        );

        // Update wind direction arrow (HTML overlay)
        // Add 180° to show where wind is GOING, not where it's coming from
        const windArrow = document.getElementById('windArrow');
        if (windArrow && data.wind_direction_deg !== null) {
            windArrow.style.transform = `rotate(${data.wind_direction_deg + 180}deg)`;
        }

        // Update last update time text
        const timestamp = data.last_updated.endsWith('Z') ? data.last_updated : data.last_updated + 'Z';
        const lastUpdate = new Date(timestamp);
        const now = new Date();
        const diffMinutes = Math.floor((now - lastUpdate) / 1000 / 60);
        const lastUpdateEl = document.getElementById('lastUpdateTime');
        if (lastUpdateEl) {
            lastUpdateEl.textContent = diffMinutes < 1 ? 'just now' : `${diffMinutes} min ago`;
        }
    },

    /**
     * Fetch lamp data from API
     */
    fetchLampData: function() {
        const url = DashboardConfig.API.ARDUINO_DATA.replace('{id}', this.arduinoId);

        return fetch(url)
            .then(response => response.json())
            .then(data => {
                if (data.data_available) {
                    // Update cache, the animate loop will handle the drawing
                    this.cachedData = data;
                } else {
                    this.cachedData = null; // empty strips, not another beach's sea
                }
            })
            .catch(error => {
                console.error('Error fetching lamp data:', error);
            });
    },

    /**
     * Update theme without reinitializing
     * @param {string} themeName - New theme name
     */
    updateTheme: function(themeName) {
        this.currentTheme = themeName;

        // Force immediate redraw - animation loop will continue from here
        if (this.cachedData) {
            this.updateLEDVisualization(this.cachedData);
        } else if (this.imageLoaded) {
            // Even without data, redraw the board with new theme colors
            LEDVisualizationCore.drawSurfboard(
                this.ctx, this.canvas,
                0, 0, 0,
                ThemeManager.getTheme(this.currentTheme),
                null,
                this.lampImage,
                this.time
            );
        }
    },

    /**
     * Stop all intervals (cleanup)
     */
    destroy: function() {
        if (this.fetchInterval) {
            clearInterval(this.fetchInterval);
            this.fetchInterval = null;
        }
        if (this.animationFrameId) {
            cancelAnimationFrame(this.animationFrameId);
            this.animationFrameId = null;
        }
    }
};

// Make globally available
if (typeof window !== 'undefined') {
    window.LEDDataFetcher = LEDDataFetcher;
}
