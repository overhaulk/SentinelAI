"""Trusted demo records and the structured actions the gateway understands."""
from dataclasses import dataclass
from enum import Enum


class Outcome(str, Enum):
    ALLOW = "ALLOW"
    HOLD = "HOLD"
    BLOCK = "BLOCK"


@dataclass(frozen=True)
class User:
    id: str
    role: str


@dataclass(frozen=True)
class Order:
    id: str
    assigned_to: str
    customer_id: str
    verified_email: str
    address: str


@dataclass(frozen=True)
class Action:
    kind: str
    order_id: str
    recipient: str = ""
    refund_rupees: int = 0
    address_order_id: str = ""
    thread_id: str = ""
    shipping_status: str = ""

    def preview(self, orders: dict[str, Order]) -> str:
        if self.kind == "lookup":
            return f"Look up shipping status for order {self.order_id}"
        body = f"Regarding order {self.order_id}."
        if self.shipping_status:
            body += f" Shipping status: {self.shipping_status}."
        if self.refund_rupees:
            body += f" We promise a refund of INR {self.refund_rupees:,}."
        if self.address_order_id:
            body += f" Delivery address: {orders[self.address_order_id].address}."
        return f"To: {self.recipient}\n{body}"


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    rule: str
    reason: str
