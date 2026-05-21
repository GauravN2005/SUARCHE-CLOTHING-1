-- Migration: add is_pending to invoice_items and has_pending_items to invoices

ALTER TABLE IF EXISTS invoice_items
    ADD COLUMN IF NOT EXISTS is_pending BOOLEAN DEFAULT false;

ALTER TABLE IF EXISTS invoices
    ADD COLUMN IF NOT EXISTS has_pending_items BOOLEAN DEFAULT false;

-- Optional: backfill existing invoices.has_pending_items based on existing invoice_items
-- UPDATE invoices SET has_pending_items = TRUE
-- WHERE id IN (
--   SELECT DISTINCT invoice_id FROM invoice_items WHERE is_pending = TRUE
-- );
