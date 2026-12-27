// Abgelaufene Anmeldung: bei 401 neu laden, der Server leitet dann zum Login
(function() {
    const originalFetch = window.fetch;
    window.fetch = async function(...args) {
        const response = await originalFetch.apply(this, args);
        if (response.status === 401) location.reload();
        return response;
    };
})();
