// Supabase Configuration
// Disconnected from live client Supabase instance for local fixing/testing.
const SUPABASE_URL = window.APP_CONFIG?.SUPABASE_URL || '';
const SUPABASE_ANON_KEY = window.APP_CONFIG?.SUPABASE_ANON_KEY || '';

// Initialize Supabase client only when credentials are configured
let supabaseClient = null;

if (SUPABASE_URL && SUPABASE_ANON_KEY) {
    try {
        const { createClient } = window.supabase;
        supabaseClient = createClient(SUPABASE_URL, SUPABASE_ANON_KEY);
        console.log('✓ Supabase client initialized successfully');
    } catch (error) {
        console.error('✗ Failed to initialize Supabase client:', error);
    }
} else {
    console.warn('⚠ Supabase client disconnected (no SUPABASE_URL / SUPABASE_ANON_KEY configured)');
}
