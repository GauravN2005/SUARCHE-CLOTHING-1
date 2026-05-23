from supabase_client import get_supabase
import traceback

supabase = get_supabase()

invoice_id = "59397553-9c0c-461a-85cc-3f56adf27ea1" # INV-00751

missing_items = [
    {
        "invoice_id": invoice_id,
        "item_name": "Shirt",
        "quantity": 1,
        "size": "6",
        "unit_price": 580.0,
        "quantity_shipped": 1,
        "quantity_pending": 0
    },
    {
        "invoice_id": invoice_id,
        "item_name": "PT suit",
        "quantity": 1,
        "size": "26",
        "unit_price": 1200.0,
        "quantity_shipped": 1,
        "quantity_pending": 0
    },
    {
        "invoice_id": invoice_id,
        "item_name": "PT Socks",
        "quantity": 1,
        "size": "4",
        "unit_price": 90.0,
        "quantity_shipped": 1,
        "quantity_pending": 0
    }
]

print("Attempting to insert missing items for INV-00751...")
for item in missing_items:
    try:
        resp = supabase.table("invoice_items").insert(item).execute()
        print(f"Successfully inserted: {item['item_name']}, response: {resp.data}")
    except Exception as e:
        print(f"Failed to insert: {item['item_name']}")
        print(traceback.format_exc())

print("\nVerifying final items for INV-00751:")
items_resp = supabase.table("invoice_items").select("*").eq("invoice_id", invoice_id).execute()
for it in items_resp.data:
    print(it)
