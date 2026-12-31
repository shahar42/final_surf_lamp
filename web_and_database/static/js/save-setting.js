/**
 * Saving a setting: one request, one message to the user.
 */

const LAMP_WILL_UPDATE = `Saved. Your lamp will update within ${window.LAMP_FETCH_INTERVAL_MINUTES} minutes.`;

const Toast = {
    timer: null,

    show: function(message, isError = false) {
        const toast = document.getElementById('toast');
        toast.textContent = message;
        toast.classList.toggle('error', isError);
        if (toast.showPopover) {
            // Reopening moves it above a sheet that was opened in the meantime
            if (toast.matches(':popover-open')) toast.hidePopover();
            toast.showPopover();
        }
        clearTimeout(this.timer);
        this.timer = setTimeout(() => this.hide(), isError ? 6000 : 3000);
    },

    hide: function() {
        const toast = document.getElementById('toast');
        toast.textContent = '';
        if (toast.hidePopover && toast.matches(':popover-open')) toast.hidePopover();
    }
};

/**
 * Save a setting and tell the user how it went.
 * @returns {Promise<boolean>} false if it was not saved: the caller restores its control
 */
async function saveSetting(url, body, message = LAMP_WILL_UPDATE) {
    const result = await ApiClient.post(url, body);
    // An expired login redirects to the login page, which answers 200 without "success"
    const saved = result.ok && result.data.success === true;
    if (saved) {
        if (message) Toast.show(message);
    } else {
        Toast.show(result.ok ? 'Not saved. Please refresh the page and log in again.' : result.data.message, true);
    }
    return saved;
}

/**
 * Open the dashboard again with fresh data, and show a message there.
 * Not reload(): browsers skip the cross-fade in dashboard.css on it.
 */
function reopenDashboard(message) {
    sessionStorage.setItem('dashboardMessage', message);
    window.location.replace(window.location.pathname);
}

function showReopenMessage() {
    const message = sessionStorage.getItem('dashboardMessage');
    sessionStorage.removeItem('dashboardMessage');
    if (message) Toast.show(message);
}
