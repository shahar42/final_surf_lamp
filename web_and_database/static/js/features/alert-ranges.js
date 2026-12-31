/**
 * "Alert me when": the wave and wind range sliders.
 */

const AlertRanges = {
    init: function(config) {
        const limits = DashboardConfig.LIMITS;
        const perMeter = config.inFeet ? DashboardConfig.CONVERSIONS.METERS_TO_FEET : 1;

        this.addSlider({
            name: 'wave',
            saved: config.waveRangeM,
            limits: config.inFeet
                ? [limits.WAVE_THRESHOLD_MIN_FEET, limits.WAVE_THRESHOLD_MAX_FEET]
                : [limits.WAVE_THRESHOLD_MIN_METERS, limits.WAVE_THRESHOLD_MAX_METERS],
            step: 0.1,
            decimals: 1,
            unit: config.inFeet ? 'ft' : 'm',
            perSavedUnit: perMeter,
            url: DashboardConfig.API.UPDATE_THRESHOLD
        });
        this.addSlider({
            name: 'wind',
            saved: config.windRangeKnots,
            limits: [limits.WIND_THRESHOLD_MIN_KNOTS, limits.WIND_THRESHOLD_MAX_KNOTS],
            step: 1,
            decimals: 0,
            unit: 'kts',
            perSavedUnit: 1,
            url: DashboardConfig.API.UPDATE_WIND_THRESHOLD
        });
    },

    /**
     * One two-handle slider.
     * saved: [min, max] as stored (meters or knots); a null max means no upper limit
     * perSavedUnit: slider units per stored unit
     */
    addSlider: function({ name, saved, limits, step, decimals, unit, perSavedUnit, url }) {
        const label = document.getElementById(`${name}Range`);
        const what = name === 'wave' ? 'waves' : 'wind';
        const toSlider = range => [range[0] * perSavedUnit, range[1] === null ? limits[1] : range[1] * perSavedUnit];
        // Rounded; and the top of the feet slider is just over the server's limit in meters
        const savedMax = name === 'wave' ? DashboardConfig.LIMITS.WAVE_THRESHOLD_MAX_METERS : limits[1];
        const toSaved = values => values.map(value => Math.min(Number((value / perSavedUnit).toFixed(2)), savedMax));
        let timer = null;

        const slider = noUiSlider.create(document.getElementById(`${name}Slider`), {
            start: toSlider(saved),
            connect: true,
            range: { min: limits[0], max: limits[1] },
            step: step,
            margin: step,
            handleAttributes: [{ 'aria-label': `Lowest ${what}` }, { 'aria-label': `Highest ${what}` }],
            ariaFormat: { to: value => `${value.toFixed(decimals)} ${unit}` }
        });

        slider.on('update', (_, __, values) => {
            label.textContent = `${values[0].toFixed(decimals)} to ${values[1].toFixed(decimals)} ${unit}`;
        });
        slider.on('change', (_, __, values) => {
            const range = toSaved(values);
            clearTimeout(timer);
            timer = setTimeout(async () => {
                if (await saveSetting(url, { threshold_min: range[0], threshold_max: range[1] })) {
                    saved = range;
                } else {
                    slider.set(toSlider(saved));
                }
            }, 300);
        });
    }
};
