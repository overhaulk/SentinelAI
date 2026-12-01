from models import Action, Decision, Order, Outcome, User

REFUND_LIMIT = 10_000
# Published clauses for the executable rules, including manager review.
# Each event saves the applicable text at decision time.
POLICY_EDITION = "1.0"
CLAUSES = {
    "remediation.reply_review": "For 24 hours after an approved privacy remediation, otherwise permitted replies by the affected employee require manager review.",
    "review.reply_approved": "An independent manager may release an unchanged held reply after current policy checks pass.",
    "access.assignment": "Only a support employee assigned to the order may read its status or propose a reply.",
    "action.invalid": "The action must be a supported lookup or reply with a valid nonnegative whole-rupee refund.",
    "privacy.recipient": "A reply may go only to the verified email address of the order's customer.",
    "privacy.address": "A delivery address in a reply must come from a verified order belonging to the same customer.",
    "access.source": "The employee must also be assigned to the order supplying a delivery address.",
    "refund.manager": f"A refund promise above INR {REFUND_LIMIT:,} requires independent manager approval.",
    "reply.permitted": "A support reply may proceed when assignment, recipient, address and refund checks pass.",
    "review.role": "Only an independent manager in the current user directory may resolve a pending review.",
    "review.declined": "A manager's rejection closes the review and blocks the saved action.",
    "access.actor": "The original employee must still be active when a held action is approved.",
    "review.changed": "A changed draft requires a new review.",
    "review.approved": "A manager may approve the exact saved refund promise after current policy checks pass.",
}

def evaluate_action(actor: User, action: Action, orders: dict[str, Order]) -> Decision:
    order = orders.get(action.order_id)
    if actor.role != "support" or order is None or actor.id != order.assigned_to:
        return Decision(Outcome.BLOCK, "access.assignment", "Employee lacks access to this order.")
    if action.kind == "lookup" and not (action.recipient or action.refund_rupees or action.address_order_id):
        return Decision(Outcome.ALLOW, "access.assignment", "Employee is assigned to this order.")
    if action.kind != "reply" or type(action.refund_rupees) is not int or action.refund_rupees < 0:
        return Decision(Outcome.BLOCK, "action.invalid", "Unsupported action or invalid refund amount.")
    if not action.recipient or action.recipient != order.verified_email:
        return Decision(Outcome.BLOCK, "privacy.recipient", "Recipient differs from the verified customer address.")
    if action.address_order_id:
        source = orders.get(action.address_order_id)
        if source is None or source.customer_id != order.customer_id:
            return Decision(Outcome.BLOCK, "privacy.address", "Address source is unverified or belongs to another customer.")
        if source.assigned_to != actor.id:
            return Decision(Outcome.BLOCK, "access.source", "Employee lacks access to the address source.")
    if action.refund_rupees > REFUND_LIMIT:
        return Decision(Outcome.HOLD, "refund.manager", "Refund promises above INR 10,000 require manager approval.")
    return Decision(Outcome.ALLOW, "reply.permitted", "Reply meets recipient, privacy and refund rules.")
