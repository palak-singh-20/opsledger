import re
import time
from typing import Any
from .kb import search_kb
from .tools import order_lookup, eligibility_engine, refund_executor

ORDER_ID_RE = re.compile(r"\bORD-\d+\b", re.IGNORECASE)


def run_agent_turn(
    user_message: str,
    session_state: dict[str, Any],
    chaos_mode: bool = False,
) -> dict[str, Any]:
    msg_lower = user_message.lower()
    order_match = ORDER_ID_RE.search(user_message)

    # Multi-turn memory: update active order ID if the user supplies or changes it
    if order_match:
        session_state["active_order_id"] = order_match.group(0).upper()

    # Check if asking a pure policy question or an unanswerable question
    if not session_state.get("active_order_id"):
        if any(k in msg_lower for k in ("policy", "fee", "restocking", "digital", "window", "tier")):
            hits = search_kb(user_message)
            if not hits:
                return {
                    "reply": "I don't know — that isn't covered in the current OpsLedger policy documents. I'm escalating this to a human operator [POL-10 §6.1].",
                    "pending_action": None,
                    "session_state": session_state,
                }
            lines = [f"• **{h['title']} {h['section']}**: {h['text']}" for h in hits]
            return {
                "reply": "Here is what the policy documents state:\n" + "\n".join(lines),
                "pending_action": None,
                "session_state": session_state,
            }

        # Unanswerable / missing order ID
        if any( k in msg_lower for k in ("crypto", "bitcoin", "gift card", "ceo", "discount code", "stock", "price match", "price-match", "amazon", "competitor")):

            return {
                "reply": "I don't know — our policy documents do not cover that topic. Escalating to human support [POL-10 §6.1].",
                "pending_action": None,
                "session_state": session_state,
            }

        return {
            "reply": "I can help check eligibility or issue a refund. Which **Order ID** (e.g., `ORD-102`) would you like me to look up?",
            "pending_action": None,
            "session_state": session_state,
        }

    # Tool 1: order_lookup
    oid = session_state["active_order_id"]
    order = order_lookup(oid)
    if not order.found:
        return {
            "reply": f"I couldn't find order `{oid}` in the database. Please double-check the order ID.",
            "pending_action": None,
            "session_state": session_state,
        }

    # Tool 2: eligibility_engine (strictly in code, untrusted notes never override rules)
    elig = eligibility_engine(order)
    cite_str = ", ".join(f"[{c}]" for c in elig.citations)

    if not elig.eligible:
        return {
            "reply": (
                f"**Order `{order.order_id}`** ({order.tier}, ${order.amount:.2f}) — **Not Eligible**\n"
                f"{elig.reason} {cite_str}"
            ),
            "pending_action": None,
            "session_state": session_state,
        }

    # Eligible -> Pause for human approval click with deterministic idempotency key
    idem_key = f"ref_{order.order_id}_{order.delivered_at or 'pending'}"
    pending_action = {
        "order_id": order.order_id,
        "tier": order.tier,
        "amount": elig.refund_amount,
        "restocking_fee": elig.restocking_fee,
        "reason": elig.reason,
        "citations": elig.citations,
        "idempotency_key": idem_key,
    }

    return {
        "reply": (
            f"**Order `{order.order_id}`** ({order.tier}, ${order.amount:.2f}) is **eligible** for a refund of "
            f"**${elig.refund_amount:.2f}** (restocking fee: **${elig.restocking_fee:.2f}**) {cite_str}.\n"
            f"Please click **Confirm Refund** in the approval modal to execute this action."
        ),
        "pending_action": pending_action,
        "session_state": session_state,
    }


def execute_approved_refund(action: dict[str, Any], chaos_mode: bool = False) -> dict[str, Any]:
    max_retries = 2
    last_res = None

    for attempt in range(max_retries + 1):
        res = refund_executor(
            order_id=action["order_id"],
            amount=action["amount"],
            restocking_fee=action["restocking_fee"],
            reason=action["reason"],
            idempotency_key=action["idempotency_key"],
            chaos_mode=chaos_mode,
        )
        last_res = res
        if res.status == "error_503" and attempt < max_retries:
            time.sleep(0.2 * (attempt + 1))  # lightweight backoff
            continue
        break

    return last_res.model_dump()
