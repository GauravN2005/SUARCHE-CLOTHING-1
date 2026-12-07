-- Migration: Enable Row Level Security (RLS) & Sequences
-- Description: Locks down direct public client access on domain tables and initializes sequence for invoice numbers.

-- 1. Create Invoice Number Sequence
CREATE SEQUENCE IF NOT EXISTS invoice_number_seq START WITH 1 INCREMENT BY 1;

-- 2. Enable Row Level Security (RLS) on all domain tables
ALTER TABLE IF EXISTS schools ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS students ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS invoice_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS uniform_prices ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS school_stocks ENABLE ROW LEVEL SECURITY;

-- 3. Define basic read-only public RLS policies (Write operations restricted to backend API)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'Allow public select on schools') THEN
        CREATE POLICY "Allow public select on schools" ON schools FOR SELECT USING (TRUE);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'Allow public select on uniform_prices') THEN
        CREATE POLICY "Allow public select on uniform_prices" ON uniform_prices FOR SELECT USING (TRUE);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'Allow public select on school_stocks') THEN
        CREATE POLICY "Allow public select on school_stocks" ON school_stocks FOR SELECT USING (TRUE);
    END IF;
END $$;
