// Supabase Configuration
// This file contains the Supabase credentials and client initialization

const SUPABASE_URL = window.APP_CONFIG?.SUPABASE_URL || 'https://your-project-ref.supabase.co/';
const SUPABASE_ANON_KEY = window.APP_CONFIG?.SUPABASE_ANON_KEY || 'your-supabase-anon-key';

// Initialize Supabase client
let supabaseClient;

try {
    const { createClient } = window.supabase;
    supabaseClient = createClient(SUPABASE_URL, SUPABASE_ANON_KEY);
    console.log('✓ Supabase client initialized successfully');
} catch (error) {
    console.error('✗ Failed to initialize Supabase client:', error);
}
