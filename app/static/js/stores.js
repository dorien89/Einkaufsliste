// Gewählter Laden: gilt pro Gerät, weil zwei Leute gleichzeitig in
// verschiedenen Läden sein können. Die Reihenfolge selbst liegt auf dem Server.
const STORE_LS_KEY = 'sl_store';

function currentStore(stores) {
    const id = parseInt(localStorage.getItem(STORE_LS_KEY));
    return stores.find(s => s.id === id) || stores[0];
}

function renderStoreSwitch(container, stores, onChange) {
    const active = currentStore(stores);
    container.replaceChildren(...stores.map(s => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'store-btn' + (s === active ? ' active' : '');
        btn.setAttribute('aria-pressed', s === active);
        btn.textContent = s.name;
        btn.onclick = () => {
            localStorage.setItem(STORE_LS_KEY, s.id);
            onChange();
        };
        return btn;
    }));
}
