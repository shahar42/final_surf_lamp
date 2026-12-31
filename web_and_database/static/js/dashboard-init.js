/**
 * Dashboard start-up. The template passes the user's settings to initDashboard().
 */

// Dark grooves behind the LED strips, drawn by led-visualization/core.js
window.underlayerConfig = {
    left: { xOffset: 0, yOffset: 0, opacity: 0.13, color: '#000000' },
    center: { xOffset: 0, yOffset: 0, opacity: 0.13, color: '#000000' },
    right: { xOffset: 0, yOffset: 0, opacity: 0.13, color: '#000000' }
};

/** Open a sheet with focus on its title, so a phone doesn't pop up the keyboard. */
function openSheet(sheet) {
    sheet.showModal();
    sheet.querySelector('h2').focus();
}

function initSheets() {
    document.querySelectorAll('.sheet').forEach(sheet => {
        sheet.addEventListener('click', event => {
            if (event.target === sheet || event.target.closest('[data-close]')) sheet.close();
        });
    });
    document.getElementById('moreButton').addEventListener('click', () => {
        openSheet(document.getElementById('moreSheet'));
    });
}

function initDashboard(config) {
    initSheets();
    LEDDataFetcher.init(config.arduinoId, config.theme);
    LocationUpdate.init(config.location);
    AlertRanges.init(config);
    ThemePicker.init(config.theme);
    LampSettings.init(config);
    ErrorReport.init();
    Broadcasts.init();
    ArduinoManagement.init();
    showReopenMessage();
}
