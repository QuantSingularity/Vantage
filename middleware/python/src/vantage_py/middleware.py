"""Request metrics and access logging for ASGI and Flask applications."""

import logging
import time

from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from .metrics import (
    HTTP_REQUEST_DURATION,
    HTTP_REQUEST_SIZE,
    HTTP_REQUESTS_IN_FLIGHT,
    HTTP_REQUESTS_TOTAL,
    HTTP_RESPONSE_SIZE,
)

UNMATCHED = "unmatched"
_SKIP_PATHS = ("/metrics", "/health")
_METHODS = frozenset(
    "CONNECT DELETE GET HEAD OPTIONS PATCH POST PUT QUERY TRACE".split()
)
OTHER_METHOD = "_OTHER"


def _record(logger, service, method, route, status, elapsed, sent, received):
    # Clients can send any token as a method, so unknown ones share one series.
    method_label = method if method in _METHODS else OTHER_METHOD
    HTTP_REQUESTS_TOTAL.labels(
        method=method_label, route=route, status=str(status), service=service
    ).inc()
    labels = {"method": method_label, "route": route, "service": service}
    HTTP_REQUEST_DURATION.labels(**labels).observe(elapsed)
    HTTP_REQUEST_SIZE.labels(**labels).observe(received)
    HTTP_RESPONSE_SIZE.labels(**labels).observe(sent)

    if status >= 500:
        level = logging.ERROR
    elif status >= 400:
        level = logging.WARNING
    else:
        level = logging.INFO
    logger.log(
        level,
        "%s %s %s",
        method,
        route,
        status,
        extra={
            "http.method": method,
            "http.route": route,
            "http.status_code": status,
            "http.duration_ms": round(elapsed * 1000, 2),
        },
    )


def _mount_template(routes, mounted: str) -> str:
    """Turn the concrete mount prefix of a request back into its template."""
    if not mounted:
        return ""
    from starlette.routing import Mount

    for route in routes:
        if not isinstance(route, Mount):
            continue
        match = route.path_regex.match(mounted + "/")
        if match:
            rest = match.group("path").rstrip("/")
            inner = f"/{rest}" if rest else ""
            return route.path + _mount_template(route.routes, inner)
    # An unknown kind of mount must not put request values into a label.
    return "/{mount}"


def _asgi_route(scope, routes, entry_root: str, outer_params: bool) -> str:
    """Return the route template so metric label cardinality stays bounded."""
    context = scope.get("fastapi", {}).get("effective_route_context")
    path = getattr(context, "path", None) or getattr(scope.get("route"), "path", None)

    if path is None and "endpoint" in scope:
        for route in getattr(scope.get("app"), "routes", []):
            if getattr(route, "endpoint", None) is scope["endpoint"]:
                path = route.path
                break

    if path is None:
        return UNMATCHED
    # Mounts append their prefix to root_path with real parameter values filled
    # in. entry_root is what was there before this application routed anything:
    # a server prefix, plus outer mounts when this is itself a sub-application.
    root_path = scope.get("root_path", "")
    prefix = entry_root
    if outer_params and prefix:
        prefix = "/{mount}"
    if "app_root_path" in scope and root_path.startswith(entry_root):
        return prefix + _mount_template(routes, root_path[len(entry_root) :]) + path
    return root_path + path


class VantageMiddleware:
    def __init__(self, app, service: str, logger: logging.Logger, routes=()):
        self.app = app
        self.routes = routes
        self.service = service
        self.logger = logger

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in _SKIP_PATHS:
            await self.app(scope, receive, send)
            return

        status, sent, received = 500, 0, 0
        # Routing updates the scope in place, so read these before it runs.
        entry_root = scope.get("root_path", "")
        outer_params = bool(scope.get("path_params"))

        async def counting_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            return message

        async def counting_send(message):
            nonlocal status, sent
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body":
                sent += len(message.get("body", b""))
            await send(message)

        in_flight = HTTP_REQUESTS_IN_FLIGHT.labels(service=self.service)
        in_flight.inc()
        start = time.perf_counter()
        try:
            await self.app(scope, counting_receive, counting_send)
        except Exception:
            status = 500
            raise
        finally:
            in_flight.dec()
            _record(
                self.logger,
                self.service,
                scope["method"],
                _asgi_route(scope, self.routes, entry_root, outer_params),
                status,
                time.perf_counter() - start,
                sent,
                received,
            )


def add_asgi_routes(app, service: str, version: str) -> None:
    from starlette.responses import JSONResponse, Response

    async def metrics_endpoint(request):
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    async def health_endpoint(request):
        return JSONResponse({"status": "ok", "service": service, "version": version})

    app.add_route("/metrics", metrics_endpoint)
    app.add_route("/health", health_endpoint)


def instrument_flask(app, service: str, version: str, logger) -> None:
    import flask

    in_flight = HTTP_REQUESTS_IN_FLIGHT.labels(service=service)

    @app.before_request
    def before():
        if flask.request.path in _SKIP_PATHS:
            return
        flask.g.vantage_start = time.perf_counter()
        flask.g.vantage_status = 500
        flask.g.vantage_sent = 0
        in_flight.inc()

    @app.after_request
    def after(response):
        flask.g.vantage_status = response.status_code
        flask.g.vantage_sent = response.calculate_content_length() or 0
        return response

    @app.teardown_request
    def teardown(_error):
        start = flask.g.pop("vantage_start", None)
        if start is None:
            return
        in_flight.dec()
        rule = flask.request.url_rule
        _record(
            logger,
            service,
            flask.request.method,
            rule.rule if rule is not None else UNMATCHED,
            flask.g.vantage_status,
            time.perf_counter() - start,
            flask.g.vantage_sent,
            flask.request.content_length or 0,
        )

    app.add_url_rule(
        "/metrics",
        "vantage_metrics",
        lambda: flask.Response(generate_latest(), content_type=CONTENT_TYPE_LATEST),
    )
    app.add_url_rule(
        "/health",
        "vantage_health",
        lambda: {"status": "ok", "service": service, "version": version},
    )
