/**
 * Settings in the More sheet: brightness, quiet hours, sleep, units.
 */

const LampSettings = {
    init: function(config) {
        const api = DashboardConfig.API;

        this.bindChoice('brightnessChoice', config.brightness, value =>
            saveSetting(api.UPDATE_BRIGHTNESS, { brightness: Number(value) }));

        this.bindChoice('unitChoice', config.inFeet ? 'feet' : 'meters', async value => {
            const saved = await saveSetting(api.UPDATE_UNIT_PREFERENCE, { unit_preference: value }, null);
            if (saved) reopenDashboard('Saved.');
            return saved;
        });

        this.bindSwitch('quietHoursSwitch', config.quietHours, enabled =>
            saveSetting(api.TOGGLE_QUIET_HOURS, { enabled }));

        if (document.getElementById('sleepSwitch')) this.bindSleep(config.sleep);
    },

    /** A row of buttons where one is chosen. save(value) resolves to false if it failed. */
    bindChoice: function(id, current, save) {
        const buttons = [...document.getElementById(id).querySelectorAll('button')];
        const show = value => buttons.forEach(button =>
            button.setAttribute('aria-pressed', button.dataset.value === String(value)));
        show(current);
        buttons.forEach(button => button.addEventListener('click', async () => {
            const value = button.dataset.value;
            if (value === String(current)) return;
            const before = current;
            current = value;
            show(current);
            if (!await save(value) && current === value) {
                current = before;
                show(current);
            }
        }));
    },

    /** An on/off switch. save(enabled) resolves to false if it failed. */
    bindSwitch: function(id, enabled, save) {
        const button = document.getElementById(id);
        const show = value => button.setAttribute('aria-checked', value);
        show(enabled);
        button.addEventListener('click', async () => {
            button.disabled = true;
            enabled = !enabled;
            show(enabled);
            if (!await save(enabled)) {
                enabled = !enabled;
                show(enabled);
            }
            button.disabled = false;
        });
    },

    /** Both times are always sent, so sleep is never on without a schedule. */
    bindSleep: function(sleep) {
        const times = document.getElementById('sleepTimes');
        const inputs = { start: document.getElementById('sleepStart'), end: document.getElementById('sleepEnd') };
        const save = next => saveSetting(DashboardConfig.API.UPDATE_OFF_TIMES,
            { enabled: next.enabled, start_time: next.start, end_time: next.end });
        const show = () => {
            times.hidden = !sleep.enabled;
            inputs.start.value = sleep.start;
            inputs.end.value = sleep.end;
        };
        show();

        this.bindSwitch('sleepSwitch', sleep.enabled, async enabled => {
            const saved = await save({ ...sleep, enabled });
            if (saved) sleep = { ...sleep, enabled };
            show();
            return saved;
        });

        Object.entries(inputs).forEach(([key, input]) => input.addEventListener('change', async () => {
            const next = { ...sleep, [key]: input.value };
            if (input.value && await save(next)) sleep = next;
            show();
        }));
    }
};
