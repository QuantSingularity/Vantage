"""FastAPI demo service instrumented with Vantage."""

import asyncio
import random

from fastapi import FastAPI, HTTPException
from vantage_py import Vantage

vantage = Vantage.from_env()
app = FastAPI(title="Vantage Demo Service")
vantage.instrument(app)

logger = vantage.get_logger(__name__)
tracer = vantage.get_tracer()


@app.get("/")
async def root():
    return {"service": "vantage-demo", "status": "ok"}


@app.get("/orders/{order_id}")
async def get_order(order_id: str):
    with tracer.start_as_current_span("fetch-order") as span:
        span.set_attribute("order.id", order_id)

        await asyncio.sleep(random.uniform(0.01, 0.08))

        if order_id == "fail":
            raise HTTPException(status_code=404, detail="Order not found")

        amount = round(random.uniform(10, 5000), 2)
        logger.info("Order fetched", extra={"order_id": order_id, "amount": amount})

        vantage.track_business_event(
            "order_fetched", status="success", value=amount, metric_name="order_amount"
        )

        return {"order_id": order_id, "amount": amount, "status": "fulfilled"}


@app.post("/payments")
async def process_payment(amount: float = 100.0):
    with tracer.start_as_current_span("process-payment") as span:
        span.set_attribute("payment.amount", amount)

        await asyncio.sleep(random.uniform(0.02, 0.15))

        success = random.random() > 0.05  # 95% success rate
        status = "success" if success else "failed"

        vantage.track_business_event(
            "payment_processed",
            status=status,
            value=amount,
            metric_name="payment_amount",
        )
        logger.info("Payment processed", extra={"amount": amount, "status": status})

        if not success:
            raise HTTPException(status_code=500, detail="Payment gateway error")

        return {"status": status, "amount": amount}


@app.get("/slow")
async def slow_endpoint():
    """Slow responses for exercising latency alerts."""
    delay = random.uniform(0.1, 1.2)
    await asyncio.sleep(delay)
    return {"delay_ms": round(delay * 1000)}


@app.get("/error")
async def error_endpoint():
    """Always fails, for exercising error rate alerts."""
    raise HTTPException(status_code=500, detail="Deliberate error for alert testing")
