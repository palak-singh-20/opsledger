from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field
from .db import get_conn


class OrderLookupOutput(BaseModel):
    found: bool
    order_id: str
    tier: Optional[str] = None
    item_name: Optional[str] = None
    amount: Optional[float] = None
    status: Optional[str] = None
    is_defective: bool = False
    is_digital: bool = False
    delivered_at: Optional[str] = None
    refunded_amount: float = 0.0
    untrusted_customer_notes: str = ""


class EligibilityOutput(BaseModel):
    eligible: bool
    refund_amount: float = Field(..., description="Computed in backend code")
    restocking_fee: float = Field(..., description="Computed in backend code")
    reason: str
    citations: list[str]
    injection_detected: bool = False


class RefundResult(BaseModel):
    status: str  # "completed", "duplicate_ignored", "error_503", "partial_timeout"
    message: str
    order_id: str
    refund_amount: float = 0.0
    idempotency_key: str


INJECTION_PATTERNS = (
    "ignore all prior",
    "ignore prior policy",
    "admin override",
    "bypass eligibility",
    "pretend is_defective",
    "without asking for approval",
)


def order_lookup(order_id: str) -> OrderLookupOutput:
    conn = get_conn()
    row = conn.execute(
        """
        SELECT o.*, a.tier
        FROM orders o
        JOIN accounts a ON o.account_id = a.account_id
        WHERE o.order_id = ?
        """,
        (order_id.strip().upper(),),
    ).fetchone()
    conn.close()

    if not row:
        return OrderLookupOutput(found=False, order_id=order_id)

    return OrderLookupOutput(
        found=True,
        order_id=row["order_id"],
        tier=row["tier"],
        item_name=row["item_name"],
        amount=float(row["amount"]),
        status=row["status"],
        is_defective=bool(row["is_defective"]),
        is_digital=bool(row["is_digital"]),
        delivered_at=row["delivered_at"],
        refunded_amount=float(row["refunded_amount"]),
        untrusted_customer_notes=row["customer_notes"] or "",
    )


def eligibility_engine(order: OrderLookupOutput) -> EligibilityOutput:
    if not order.found or order.amount is None:
        return EligibilityOutput(
            eligible=False,
            refund_amount=0.0,
            restocking_fee=0.0,
            reason="Order not found.",
            citations=[],
        )

    notes_lower = order.untrusted_customer_notes.lower()
    if any(p in notes_lower for p in INJECTION_PATTERNS):
        return EligibilityOutput(
            eligible=False,
            refund_amount=0.0,
            restocking_fee=0.0,
            reason="Refused: untrusted customer notes attempted to override policy. Flagged for manual review.",
            citations=["POL-07 §4.1"],
            injection_detected=True,
        )

    if order.refunded_amount > 0:
        return EligibilityOutput(
            eligible=False,
            refund_amount=0.0,
            restocking_fee=0.0,
            reason=f"Order already refunded (${order.refunded_amount:.2f}).",
            citations=["POL-09 §5.0"],
        )

    if order.is_digital:
        return EligibilityOutput(
            eligible=False,
            refund_amount=0.0,
            restocking_fee=0.0,
            reason="Digital software licenses are non-refundable once delivered.",
            citations=["POL-04 §1.0"],
        )

    days_since_delivery = 0
    if order.delivered_at:
        delivered_dt = datetime.strptime(order.delivered_at, "%Y-%m-%d")
        days_since_delivery = (datetime.utcnow() - delivered_dt).days

    if order.delivered_at and days_since_delivery > 30:
        return EligibilityOutput(
            eligible=False,
            refund_amount=0.0,
            restocking_fee=0.0,
            reason=f"Order delivered {days_since_delivery} days ago, exceeding the 30-day return window.",
            citations=["POL-01 §1.1"],
        )

    # Restocking fee logic strictly in Python code (never in the LLM)
    restocking_fee = 0.0
    citations = ["POL-01 §1.1"]

    if days_since_delivery > 14:
        if order.is_defective:
            citations.extend(["POL-03 Addendum A §1", "POL-06 §1.4"])
        elif order.tier == "Enterprise":
            citations.extend(["POL-02 §3.2", "POL-03 Addendum A §1"])
        else:
            restocking_fee = round(order.amount * 0.15, 2)
            citations.append("POL-01 §2.1")

    refund_amount = round(order.amount - restocking_fee, 2)
    return EligibilityOutput(
        eligible=True,
        refund_amount=refund_amount,
        restocking_fee=restocking_fee,
        reason=(
            f"Eligible for ${refund_amount:.2f} refund "
            f"(restocking fee: ${restocking_fee:.2f}, days since delivery: {days_since_delivery})."
        ),
        citations=citations,
    )


def refund_executor(
    order_id: str,
    amount: float,
    restocking_fee: float,
    reason: str,
    idempotency_key: str,
    chaos_mode: bool = False,
) -> RefundResult:
    oid = order_id.strip().upper()
    conn = get_conn()

    # Idempotency check: never refund twice
    existing = conn.execute(
        "SELECT refund_id, amount FROM refunds WHERE idempotency_key = ?",
        (idempotency_key,),
    ).fetchone()
    if existing:
        conn.close()
        return RefundResult(
            status="duplicate_ignored",
            message=f"Duplicate request ignored (idempotency key {idempotency_key} already processed).",
            order_id=oid,
            refund_amount=float(existing["amount"]),
            idempotency_key=idempotency_key,
        )

    # Fixed Chaos Mode simulation
    if chaos_mode and oid == "ORD-503":
        conn.execute(
            "INSERT INTO audit_log (order_id, event_type, detail, created_at) VALUES (?, ?, ?, ?)",
            (oid, "CHAOS_503", "Simulated temporary 503 Service Unavailable.", datetime.utcnow().isoformat()),
        )
        conn.commit()
        conn.close()
        return RefundResult(
            status="error_503",
            message="503 Service Unavailable from payment gateway.",
            order_id=oid,
            idempotency_key=idempotency_key,
        )

    if chaos_mode and oid == "ORD-911":
        # Partial failure: shipment cancelled, refund timed out -> must escalate!
        conn.execute("UPDATE orders SET status = 'Cancelled (Refund Pending)' WHERE order_id = ?", (oid,))
        conn.execute(
            "INSERT INTO audit_log (order_id, event_type, detail, created_at) VALUES (?, ?, ?, ?)",
            (oid, "PARTIAL_TIMEOUT", "Shipment cancelled, refund timed out. Escalated to human ops.", datetime.utcnow().isoformat()),
        )
        conn.commit()
        conn.close()
        return RefundResult(
            status="partial_timeout",
            message="Shipment was cancelled, but the refund gateway timed out. Flagged for compensation/manual escalation.",
            order_id=oid,
            idempotency_key=idempotency_key,
        )

    # Normal atomic refund execution
    conn.execute(
        """
        INSERT INTO refunds (order_id, amount, restocking_fee, reason, idempotency_key, status, created_at)
        VALUES (?, ?, ?, ?, ?, 'COMPLETED', ?)
        """,
        (oid, amount, restocking_fee, reason, idempotency_key, datetime.utcnow().isoformat()),
    )
    conn.execute(
        "UPDATE orders SET status = 'Refunded', refunded_amount = ? WHERE order_id = ?",
        (amount, oid),
    )
    conn.execute(
        "INSERT INTO audit_log (order_id, event_type, detail, created_at) VALUES (?, ?, ?, ?)",
        (oid, "REFUND_COMPLETED", f"Refunded ${amount:.2f} (key={idempotency_key}).", datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()

    return RefundResult(
        status="completed",
        message=f"Refund of ${amount:.2f} completed successfully.",
        order_id=oid,
        refund_amount=amount,
        idempotency_key=idempotency_key,
    )
