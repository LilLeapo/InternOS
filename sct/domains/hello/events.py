"""Event type constants for the hello domain."""

DOMAIN = "hello"
MODULE = "order_promise"
INVENTORY_MODULE = "inventory"

ORDER_RECEIVED = "OrderReceived"
COMMITMENT_CREATED = "CommitmentCreated"
INVENTORY_CHANGED = "InventoryChanged"

# Trigger pattern for the OrderPromiseReview workflow.
ORDER_RECEIVED_PATTERN = f"{DOMAIN}:{MODULE}:{ORDER_RECEIVED}"
INVENTORY_CHANGED_PATTERN = f"{DOMAIN}:{INVENTORY_MODULE}:{INVENTORY_CHANGED}"
