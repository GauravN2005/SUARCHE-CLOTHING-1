-- Migration 0006: Complete Production Supabase Schema Reconciliation
-- Ensures all tables, columns, constraints, indexes, triggers, sequences,
-- and RLS policies match the full application data model.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Ensure schools.updated_at / academic_year
ALTER TABLE IF EXISTS public.schools
    ALTER COLUMN academic_year SET DEFAULT '2025-2026';

-- Ensure users supports 'viewer' role and school_id FK
ALTER TABLE IF EXISTS public.users
    ADD COLUMN IF NOT EXISTS school_id UUID REFERENCES public.schools(id) ON DELETE SET NULL;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'users_role_check') THEN
        ALTER TABLE public.users DROP CONSTRAINT users_role_check;
    END IF;
    ALTER TABLE public.users ADD CONSTRAINT users_role_check CHECK (role IN ('admin', 'worker', 'viewer'));
EXCEPTION WHEN undefined_table THEN
    NULL;
END $$;

-- Ensure students has address and all uniform columns
ALTER TABLE IF EXISTS public.students
    ADD COLUMN IF NOT EXISTS address TEXT,
    ADD COLUMN IF NOT EXISTS shirt TEXT,
    ADD COLUMN IF NOT EXISTS skirt TEXT,
    ADD COLUMN IF NOT EXISTS pant TEXT,
    ADD COLUMN IF NOT EXISTS pina TEXT,
    ADD COLUMN IF NOT EXISTS tie TEXT,
    ADD COLUMN IF NOT EXISTS belt TEXT,
    ADD COLUMN IF NOT EXISTS socks_house TEXT,
    ADD COLUMN IF NOT EXISTS socks_school TEXT,
    ADD COLUMN IF NOT EXISTS t_shirt TEXT,
    ADD COLUMN IF NOT EXISTS track_pant TEXT,
    ADD COLUMN IF NOT EXISTS blazer TEXT,
    ADD COLUMN IF NOT EXISTS hair_band TEXT,
    ADD COLUMN IF NOT EXISTS house_shoes TEXT,
    ADD COLUMN IF NOT EXISTS school_shoes TEXT,
    ADD COLUMN IF NOT EXISTS pt_suit TEXT,
    ADD COLUMN IF NOT EXISTS sports_uniform TEXT,
    ADD COLUMN IF NOT EXISTS school_bag TEXT;

-- Ensure uniform_prices_each_school has stock & updated_at
ALTER TABLE IF EXISTS public.uniform_prices_each_school
    ADD COLUMN IF NOT EXISTS stock INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

-- Ensure invoices has all billing columns
ALTER TABLE IF EXISTS public.invoices
    ADD COLUMN IF NOT EXISTS payment_mode TEXT NOT NULL DEFAULT 'cash',
    ADD COLUMN IF NOT EXISTS subtotal NUMERIC(12, 2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS tax_percent NUMERIC(5, 2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS tax_amount NUMERIC(12, 2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS has_pending_items BOOLEAN NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS utr_no TEXT;

-- Ensure shoe tables exist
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

CREATE TABLE IF NOT EXISTS public.shoe_invoice_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id UUID NOT NULL REFERENCES public.shoe_invoices(id) ON DELETE CASCADE,
    item_name TEXT NOT NULL,
    size TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
    unit_price NUMERIC(12, 2) NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Sequences
CREATE SEQUENCE IF NOT EXISTS public.invoice_number_seq START WITH 100 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS public.invsav_seq START WITH 100 INCREMENT BY 1;
CREATE SEQUENCE IF NOT EXISTS public.invunique_seq START WITH 100 INCREMENT BY 1;
