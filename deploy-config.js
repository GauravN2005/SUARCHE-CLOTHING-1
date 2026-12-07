// Frontend runtime config for API endpoint.
// Set API_BASE to your deployed backend URL before production deploy.
window.APP_CONFIG = {
    // Use local backend during development (localhost/127.0.0.1),
    // otherwise use the production proxy path.
    API_BASE: (function () {
        try {
            const host = window.location.hostname;
            if (host === 'localhost' || host === '127.0.0.1') {
                return `${window.location.protocol}//${host}:5000`;
            }
        } catch (e) {
            // ignore and fall back to production URL
        }
        // Production backend URL (deployed)
        return 'https://suarche-clothing-api.vercel.app';
    })()
};
