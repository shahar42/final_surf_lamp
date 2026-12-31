/**
 * "My colors": every LED theme on the dashboard, one tap to apply.
 */

const ThemePicker = {
    init: function(savedTheme) {
        // Unknown or legacy ids show the default theme, like the lamp
        this.saved = LedThemes.all[savedTheme] ? savedTheme : LedThemes.defaultId;
        this.container = document.getElementById('themes');
        this.container.replaceChildren(...Object.keys(LedThemes.all).map(id => this.themeButton(id)));
        this.show(this.saved);
    },

    themeButton: function(id) {
        const button = document.createElement('button');
        button.type = 'button';
        button.dataset.theme = id;
        button.setAttribute('aria-label', LedThemes.all[id].name);
        const colors = LedThemes.rgb(id);
        // Left to right, as on the lamp
        button.append(...['period', 'wind', 'wave'].map(strip => {
            const bar = document.createElement('i');
            bar.style.background = ThemeManager.rgbToString(colors[strip]);
            return bar;
        }));
        button.addEventListener('click', () => this.select(id));
        return button;
    },

    show: function(id) {
        this.shown = id;
        document.getElementById('themeName').textContent = LedThemes.all[id].name;
        this.container.querySelectorAll('button').forEach(button => {
            button.setAttribute('aria-pressed', button.dataset.theme === id);
        });
        // The bars next to the wave, wind and period numbers
        for (const [strip, color] of Object.entries(LedThemes.rgb(id))) {
            document.documentElement.style.setProperty(`--${strip}-strip`, ThemeManager.rgbToString(color));
        }
        LEDDataFetcher.updateTheme(id);
    },

    select: async function(id) {
        if (id === this.shown) return;
        this.show(id);
        if (await saveSetting(DashboardConfig.API.UPDATE_LED_THEME, { theme_id: id })) {
            this.saved = id;
        } else if (this.shown === id) {
            this.show(this.saved);
        }
    }
};
