# vantage-py

Traces, structured logs and Prometheus metrics for FastAPI, Starlette and Flask.

```bash
pip install -e ".[all]"
```

```python
from vantage_py import Vantage, trace_db

vantage = Vantage(service_name="payments", fluentd_host="localhost")
vantage.instrument(app, db_engine=engine)

with trace_db("SELECT", table="users"):
    ...

vantage.get_logger().info("charged", extra={"order_id": "o1"})
vantage.track_business_event("payment", value=42.0, metric_name="amount")
```

`instrument` adds `/metrics` and `/health`. Settings can also come from the
environment with `Vantage.from_env()`. Run the tests with
`pip install -e ".[test]" && pytest`.
