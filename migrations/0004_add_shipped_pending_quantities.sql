-- Migration: Add shipped/pending quantity tracking to invoice_items
-- Purpose: Track partial fulfillment - how many items are shipped vs backordered

ALTER TABLE invoice_items ADD COLUMN IF NOT EXISTS quantity_shipped INTEGER DEFAULT NULL;
ALTER TABLE invoice_items ADD COLUMN IF NOT EXISTS quantity_pending INTEGER DEFAULT NULL;

-- Create an index for easier filtering by pending status
CREATE INDEX IF NOT EXISTS idx_invoice_items_pending ON invoice_items(invoice_id, quantity_pending) WHERE quantity_pending > 0;

-- Update existing records: if is_pending=true, mark entire quantity as pending; otherwise mark as shipped
UPDATE invoice_items 
SET 
  quantity_shipped = CASE WHEN is_pending = false OR is_pending IS NULL THEN quantity ELSE 0 END,
  quantity_pending = CASE WHEN is_pending = true THEN quantity ELSE 0 END
WHERE quantity_shipped IS NULL OR quantity_pending IS NULL;

-- Add constraints to ensure values are consistent
ALTER TABLE invoice_items ADD CONSTRAINT invoice_items_quantity_check 
  CHECK (quantity_shipped + quantity_pending = quantity OR (quantity_shipped IS NULL AND quantity_pending IS NULL));

-- Create a comment explaining the logic
COMMENT ON COLUMN invoice_items.quantity_shipped IS 'Number of items already shipped to the customer';
COMMENT ON COLUMN invoice_items.quantity_pending IS 'Number of items backordered/pending fulfillment';
