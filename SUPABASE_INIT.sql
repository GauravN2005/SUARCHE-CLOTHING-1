-- ============================================================================
-- SUARCHE Clothing - Production Supabase PostgreSQL Schema
-- Idempotent initialization script for all tables, constraints, indexes,
-- sequences, updated_at triggers, and Row Level Security (RLS).
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ============================================================================
-- Helper function for automatic updated_at timestamps
-- ============================================================================
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- 1. SCHOOLS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.schools (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    school_name TEXT NOT NULL,
    address TEXT,
    contact_person TEXT,
    contact_person_number TEXT,
    academic_year TEXT DEFAULT '2025-2026',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_schools_name ON public.schools(school_name);

DROP TRIGGER IF EXISTS trg_schools_updated_at ON public.schools;
CREATE TRIGGER trg_schools_updated_at
    BEFORE UPDATE ON public.schools
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ============================================================================
-- 2. USERS TABLE (Authentication & RBAC)
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL UNIQUE,
    username TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'worker' CHECK (role IN ('admin', 'worker', 'viewer')),
    is_active BOOLEAN NOT NULL DEFAULT true,
    school_id UUID REFERENCES public.schools(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_email ON public.users(email);
CREATE INDEX IF NOT EXISTS idx_users_role ON public.users(role);
CREATE INDEX IF NOT EXISTS idx_users_school ON public.users(school_id);

DROP TRIGGER IF EXISTS trg_users_updated_at ON public.users;
CREATE TRIGGER trg_users_updated_at
    BEFORE UPDATE ON public.users
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ============================================================================
-- 3. UNIFORM_PRICES TABLE (Structured Product Catalog)
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.uniform_prices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id UUID NOT NULL REFERENCES public.schools(id) ON DELETE CASCADE,
    item_name TEXT NOT NULL,
    db_field TEXT,
    sizes TEXT[] DEFAULT ARRAY['XS', 'S', 'M', 'L', 'XL'],
    price_map JSONB DEFAULT '{}'::jsonb,
    standard_price_map JSONB DEFAULT '{}'::jsonb,
    default_price NUMERIC(12, 2) NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_uniform_prices_school ON public.uniform_prices(school_id);
CREATE INDEX IF NOT EXISTS idx_uniform_prices_item ON public.uniform_prices(item_name);

DROP TRIGGER IF EXISTS trg_uniform_prices_updated_at ON public.uniform_prices;
CREATE TRIGGER trg_uniform_prices_updated_at
    BEFORE UPDATE ON public.uniform_prices
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ============================================================================
-- 4. UNIFORM_PRICES_EACH_SCHOOL TABLE (Per-School Pricing Configuration)
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.uniform_prices_each_school (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id UUID NOT NULL REFERENCES public.schools(id) ON DELETE CASCADE,
    item TEXT,
    standard TEXT,
    gender TEXT,
    size TEXT,
    price NUMERIC(12, 2) NOT NULL DEFAULT 0,
    stock INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_uniform_prices_each_school_school ON public.uniform_prices_each_school(school_id);
CREATE INDEX IF NOT EXISTS idx_uniform_prices_each_school_lookup ON public.uniform_prices_each_school(school_id, item, size);

DROP TRIGGER IF EXISTS trg_uniform_prices_each_school_updated_at ON public.uniform_prices_each_school;
CREATE TRIGGER trg_uniform_prices_each_school_updated_at
    BEFORE UPDATE ON public.uniform_prices_each_school
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ============================================================================
-- 5. SCHOOL_STOCKS TABLE (Inventory & Pricing per School/Standard/Gender/Size)
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.school_stocks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id UUID NOT NULL REFERENCES public.schools(id) ON DELETE CASCADE,
    item TEXT NOT NULL,
    standard TEXT,
    gender TEXT,
    size TEXT,
    price NUMERIC(12, 2) NOT NULL DEFAULT 0,
    stock INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_school_stocks_school ON public.school_stocks(school_id);
CREATE INDEX IF NOT EXISTS idx_school_stocks_item ON public.school_stocks(item);
CREATE INDEX IF NOT EXISTS idx_school_stocks_lookup ON public.school_stocks(school_id, item, size);

DROP TRIGGER IF EXISTS trg_school_stocks_updated_at ON public.school_stocks;
CREATE TRIGGER trg_school_stocks_updated_at
    BEFORE UPDATE ON public.school_stocks
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ============================================================================
-- 6. STUDENTS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.students (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id UUID NOT NULL REFERENCES public.schools(id) ON DELETE CASCADE,
    sr_no INTEGER,
    std TEXT,
    student_name TEXT NOT NULL,
    mobile_no TEXT,
    parent_name TEXT,
    gender TEXT,
    house TEXT,
    address TEXT,
    shirt TEXT,
    skirt TEXT,
    pant TEXT,
    pina TEXT,
    tie TEXT,
    belt TEXT,
    socks_house TEXT,
    socks_school TEXT,
    t_shirt TEXT,
    track_pant TEXT,
    blazer TEXT,
    hair_band TEXT,
    house_shoes TEXT,
    school_shoes TEXT,
    pt_suit TEXT,
    sports_uniform TEXT,
    school_bag TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_students_school ON public.students(school_id);
CREATE INDEX IF NOT EXISTS idx_students_school_sr ON public.students(school_id, sr_no);
CREATE INDEX IF NOT EXISTS idx_students_name ON public.students(student_name);

DROP TRIGGER IF EXISTS trg_students_updated_at ON public.students;
CREATE TRIGGER trg_students_updated_at
    BEFORE UPDATE ON public.students
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ============================================================================
-- 7. INVOICES TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.invoices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id UUID NOT NULL REFERENCES public.students(id) ON DELETE CASCADE,
    school_id UUID NOT NULL REFERENCES public.schools(id) ON DELETE CASCADE,
    invoice_number TEXT UNIQUE,
    created_by_user_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    created_by TEXT,
    status TEXT NOT NULL DEFAULT 'Draft' CHECK (status IN ('Draft', 'Paid')),
    payment_mode TEXT NOT NULL DEFAULT 'cash' CHECK (payment_mode IN ('cash', 'online')),
    subtotal NUMERIC(12, 2) NOT NULL DEFAULT 0,
    tax_percent NUMERIC(5, 2) NOT NULL DEFAULT 0,
    tax_amount NUMERIC(12, 2) NOT NULL DEFAULT 0,
    total NUMERIC(12, 2) NOT NULL DEFAULT 0,
    has_pending_items BOOLEAN NOT NULL DEFAULT false,
    utr_no TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_invoices_student ON public.invoices(student_id);
CREATE INDEX IF NOT EXISTS idx_invoices_school ON public.invoices(school_id);
CREATE INDEX IF NOT EXISTS idx_invoices_school_created ON public.invoices(school_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_invoices_status ON public.invoices(status);
CREATE INDEX IF NOT EXISTS idx_invoices_payment_mode ON public.invoices(payment_mode);

DROP TRIGGER IF EXISTS trg_invoices_updated_at ON public.invoices;
CREATE TRIGGER trg_invoices_updated_at
    BEFORE UPDATE ON public.invoices
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ============================================================================
-- 8. INVOICE_ITEMS TABLE (Line Items & Backorder Tracking)
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.invoice_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id UUID NOT NULL REFERENCES public.invoices(id) ON DELETE CASCADE,
    item_name TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1 CONSTRAINT invoice_items_qty_positive CHECK (quantity > 0),
    size TEXT,
    unit_price NUMERIC(12, 2) NOT NULL DEFAULT 0,
    is_pending BOOLEAN NOT NULL DEFAULT false,
    quantity_shipped INTEGER DEFAULT NULL,
    quantity_pending INTEGER DEFAULT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT invoice_items_quantity_check
        CHECK (quantity_shipped + quantity_pending = quantity OR (quantity_shipped IS NULL AND quantity_pending IS NULL))
);

CREATE INDEX IF NOT EXISTS idx_invoice_items_invoice ON public.invoice_items(invoice_id);
CREATE INDEX IF NOT EXISTS idx_invoice_items_pending ON public.invoice_items(invoice_id, quantity_pending)
    WHERE quantity_pending > 0;

-- ============================================================================
-- 9. SHOE_STOCKS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.shoe_stocks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id UUID NOT NULL REFERENCES public.schools(id) ON DELETE CASCADE,
    item_name TEXT NOT NULL,
    size TEXT NOT NULL,
    price NUMERIC(12, 2) NOT NULL DEFAULT 0,
    stock INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_shoe_stocks_school ON public.shoe_stocks(school_id);
CREATE INDEX IF NOT EXISTS idx_shoe_stocks_lookup ON public.shoe_stocks(school_id, item_name, size);

DROP TRIGGER IF EXISTS trg_shoe_stocks_updated_at ON public.shoe_stocks;
CREATE TRIGGER trg_shoe_stocks_updated_at
    BEFORE UPDATE ON public.shoe_stocks
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ============================================================================
-- 10. SHOE_INVOICES TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.shoe_invoices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id UUID NOT NULL REFERENCES public.schools(id) ON DELETE CASCADE,
    student_id UUID NOT NULL REFERENCES public.students(id) ON DELETE CASCADE,
    invoice_number TEXT UNIQUE,
    created_by TEXT,
    status TEXT NOT NULL DEFAULT 'Paid' CHECK (status IN ('Draft', 'Paid')),
    total NUMERIC(12, 2) NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_shoe_invoices_school ON public.shoe_invoices(school_id);
CREATE INDEX IF NOT EXISTS idx_shoe_invoices_student ON public.shoe_invoices(student_id);
CREATE INDEX IF NOT EXISTS idx_shoe_invoices_created ON public.shoe_invoices(school_id, created_at DESC);

DROP TRIGGER IF EXISTS trg_shoe_invoices_updated_at ON public.shoe_invoices;
CREATE TRIGGER trg_shoe_invoices_updated_at
    BEFORE UPDATE ON public.shoe_invoices
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ============================================================================
-- 11. SHOE_INVOICE_ITEMS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.shoe_invoice_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id UUID NOT NULL REFERENCES public.shoe_invoices(id) ON DELETE CASCADE,
    item_name TEXT NOT NULL,
    size TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
    unit_price NUMERIC(12, 2) NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_shoe_invoice_items_invoice ON public.shoe_invoice_items(invoice_id);

-- ============================================================================
-- 12. USER_SESSIONS TABLE (Optional Audit Log)
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.user_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    login_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ip_address TEXT,
    user_agent TEXT
);

CREATE INDEX IF NOT EXISTS idx_sessions_user ON public.user_sessions(user_id);

-- ============================================================================
-- 13. SEQUENCES (Collision-proof Invoice Numbering)
-- ============================================================================
CREATE SEQUENCE IF NOT EXISTS public.invoice_number_seq START WITH 100 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS public.invsav_seq START WITH 100 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS public.invunique_seq START WITH 100 INCREMENT BY 1;

-- ============================================================================
-- 14. ROW LEVEL SECURITY (RLS)
-- Locks down direct unauthenticated PostgREST access while backend API uses
-- privileged PostgreSQL connection via DATABASE_URL.
-- ============================================================================
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.schools ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.uniform_prices ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.uniform_prices_each_school ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.school_stocks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.students ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.invoice_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.shoe_stocks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.shoe_invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.shoe_invoice_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_sessions ENABLE ROW LEVEL SECURITY;
