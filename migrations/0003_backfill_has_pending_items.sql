-- Backfill `invoices.has_pending_items` for existing invoices
BEGIN;

UPDATE invoices
SET has_pending_items = TRUE
WHERE id IN (
  SELECT DISTINCT invoice_id
  FROM invoice_items
  WHERE is_pending = TRUE
);

COMMIT;
