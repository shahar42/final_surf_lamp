/**
 * LED Themes
 * Display helpers for the LED colour themes. The themes themselves are defined once,
 * in shared_config.LED_THEMES (FastLED CHSV per strip, matching the lamp firmware),
 * and injected as window.LED_THEMES by partials/shared_config_script.html.
 */

const LedThemes = {
    all: window.LED_THEMES || {},
    defaultId: window.DEFAULT_LED_THEME,

    /** Theme by id; unknown or legacy ids ('day', null) fall back to the default, like the lamp. */
    get: function(themeId) {
        return this.all[themeId] || this.all[this.defaultId];
    },

    /**
     * FastLED CHSV (0-255 each) to an [r, g, b] array.
     */
    hsvToRgb: function(h, s, v) {
        h = h / 255.0 * 360;
        s = s / 255.0;
        v = v / 255.0;

        const c = v * s;
        const x = c * (1 - Math.abs((h / 60) % 2 - 1));
        const m = v - c;

        let r, g, b;
        if (h < 60)       { r = c; g = x; b = 0; }
        else if (h < 120) { r = x; g = c; b = 0; }
        else if (h < 180) { r = 0; g = c; b = x; }
        else if (h < 240) { r = 0; g = x; b = c; }
        else if (h < 300) { r = x; g = 0; b = c; }
        else              { r = c; g = 0; b = x; }

        return [Math.round((r + m) * 255), Math.round((g + m) * 255), Math.round((b + m) * 255)];
    },

    /** RGB colours of a theme per strip: {wave, wind, period}. */
    rgb: function(themeId) {
        const theme = this.get(themeId);
        return {
            wave: this.hsvToRgb(...theme.wave),
            wind: this.hsvToRgb(...theme.wind),
            period: this.hsvToRgb(...theme.period)
        };
    }
};

if (typeof window !== 'undefined') {
    window.LedThemes = LedThemes;
}
