# vantage-node

Traces, structured logs and Prometheus metrics for Express.

Create `Vantage` before requiring `express`, or preload with
`node -r vantage-node/register app.js`.

```js
const { Vantage, traceDb } = require("vantage-node");
const vantage = new Vantage({
  serviceName: "payments",
  fluentdHost: "localhost",
});

const express = require("express");
const app = express();
vantage.instrument(app);

app.get("/users/:id", async (req, res) => {
  const user = await traceDb("SELECT", "users", () => findUser(req.params.id));
  vantage.getLogger().info("user loaded", { userId: req.params.id });
  res.json(user);
});
```

`instrument` adds `/metrics` and `/health`, and must run before your routes. Run
the tests with `npm ci && npm test`.
