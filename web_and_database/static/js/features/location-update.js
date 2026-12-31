/**
 * Beach sheet: search, pick, and show the new beach's sea.
 */

const LocationUpdate = {
    currentLocation: null,
    latestSearch: 0,

    init: function(currentLocation) {
        this.currentLocation = currentLocation;
        this.sheet = document.getElementById('beachSheet');
        this.search = document.getElementById('beachSearch');
        this.list = document.getElementById('beachList');
        this.button = document.getElementById('beachButton');

        this.button.addEventListener('click', () => {
            this.search.value = '';
            this.showBeaches('');
            openSheet(this.sheet);
        });
        this.search.addEventListener('input', () => this.showBeaches(this.search.value));
    },

    showBeaches: async function(query) {
        const search = ++this.latestSearch;
        const result = await ApiClient.get(`${DashboardConfig.API.BEACH_SEARCH}?limit=100&q=${encodeURIComponent(query)}`);
        if (search !== this.latestSearch) return;  // a newer search is on its way

        const beaches = result.ok && result.data.beaches;
        if (!beaches || !beaches.length) {
            const note = document.createElement('p');
            note.className = 'dim';
            note.textContent = beaches ? 'No beach by that name' : 'Search is unavailable right now';
            this.list.replaceChildren(note);
            return;
        }
        this.list.replaceChildren(...beaches.map(beach => this.beachButton(beach)));
    },

    beachButton: function(beach) {
        const button = document.createElement('button');
        button.type = 'button';
        button.setAttribute('aria-current', beach.name === this.currentLocation);
        const name = document.createElement('span');
        name.textContent = beach.name;
        const region = document.createElement('span');
        region.className = 'dim';
        region.textContent = beach.region;
        button.append(name, region);
        button.addEventListener('click', () => this.selectLocation(beach.name));
        return button;
    },

    selectLocation: async function(name) {
        this.sheet.close();
        if (name === this.currentLocation) return;

        const beachName = document.getElementById('beachName');
        const conditions = document.getElementById('conditions');
        const verdict = document.getElementById('verdict');
        const before = [conditions.textContent, verdict.textContent];

        beachName.textContent = name;
        conditions.textContent = `Checking the sea at ${name}...`;
        verdict.textContent = '';
        this.button.disabled = true;
        LEDDataFetcher.setDraining(true);

        // The server answers once the new beach's data has arrived
        if (await saveSetting(DashboardConfig.API.UPDATE_LOCATION, { location: name })) {
            reopenDashboard(`Saved. Your lamp will update within ${window.LAMP_FETCH_INTERVAL_MINUTES} minutes.`);
            return;
        }
        beachName.textContent = this.currentLocation;
        [conditions.textContent, verdict.textContent] = before;
        this.button.disabled = false;
        LEDDataFetcher.setDraining(false);
    }
};
