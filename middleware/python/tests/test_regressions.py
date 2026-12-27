import logging
import socket
import threading
import time

import msgpack
import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from vantage_py import Vantage, get_logger, trace_db


def requests_total(route, service, status="200", method="GET"):
    return REGISTRY.get_sample_value(
        "http_requests_total",
        {"method": method, "route": route, "status": status, "service": service},
    )


@pytest.fixture
def fluentd():
    records = []
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()

    def serve():
        connection, _ = server.accept()
        unpacker = msgpack.Unpacker(raw=False)
        while data := connection.recv(65536):
            unpacker.feed(data)
            records.extend(unpacker)

    threading.Thread(target=serve, daemon=True).start()
    yield server.getsockname()[1], records
    server.close()


def wait_for(records, message):
    deadline = time.time() + 5
    while time.time() < deadline:
        for tag, _, record in records:
            if record["message"] == message:
                return tag, record
        time.sleep(0.05)
    raise AssertionError(f"{message!r} never reached Fluentd")


def test_fluentd_records_keep_trace_ids_and_extra_fields(fluentd):
    port, records = fluentd
    vantage = Vantage("fluent-svc", fluentd_host="127.0.0.1", fluentd_port=port)
    with vantage.get_tracer().start_as_current_span("work"):
        vantage.get_logger("x").info("correlated", extra={"order_id": "o1"})
    tag, record = wait_for(records, "correlated")
    vantage.shutdown()
    assert tag == "vantage.fluent-svc"
    assert record["order_id"] == "o1"
    assert record["level"] == "info"
    assert len(record["trace_id"]) == 32
    assert len(record["span_id"]) == 16


def test_logger_requested_before_init_is_configured():
    early = get_logger("early.module")
    Vantage("late-init")
    assert early.handlers
    assert early.level == logging.INFO


def test_route_labels_are_bounded():
    app = FastAPI()
    router = APIRouter(prefix="/api")

    @router.get("/users/{user_id}")
    def user(user_id: str):
        return {}

    app.include_router(router, prefix="/root")
    mounted = FastAPI()

    @mounted.get("/items/{item_id}")
    def item(item_id: str):
        return {}

    app.mount("/sub", mounted)
    Vantage("routes-svc").instrument(app)
    client = TestClient(app)
    for index in range(5):
        client.get(f"/root/api/users/{index}")
        client.get(f"/sub/items/{index}")
        client.get(f"/missing/{index}")

    assert requests_total("/root/api/users/{user_id}", "routes-svc") == 5
    assert requests_total("/sub/items/{item_id}", "routes-svc") == 5
    assert requests_total("unmatched", "routes-svc", "404") == 5


def test_plain_starlette_routes():
    app = Starlette(
        routes=[Route("/things/{thing}", lambda request: PlainTextResponse("ok"))]
    )
    Vantage("starlette-svc").instrument(app)
    TestClient(app).get("/things/1")
    assert requests_total("/things/{thing}", "starlette-svc") == 1


def test_unhandled_exception_is_counted_once():
    app = FastAPI()

    @app.get("/boom")
    def boom():
        raise RuntimeError("boom")

    Vantage("boom-svc").instrument(app)
    TestClient(app, raise_server_exceptions=False).get("/boom")
    assert requests_total("/boom", "boom-svc", "500") == 1


@pytest.mark.parametrize("propagate", [True, False])
def test_flask_metrics_and_errors(propagate):
    flask = pytest.importorskip("flask")
    app = flask.Flask(__name__)
    app.config["PROPAGATE_EXCEPTIONS"] = propagate
    service = f"flask-{propagate}"

    @app.get("/boom/<name>")
    def boom(name):
        raise RuntimeError(name)

    Vantage(service).instrument(app)
    client = app.test_client()
    if propagate:
        with pytest.raises(RuntimeError):
            client.get("/boom/a")
    else:
        client.get("/boom/a")

    assert requests_total("/boom/<name>", service, "500") == 1
    assert client.get("/metrics").status_code == 200
    assert client.get("/health").get_json()["service"] == service
    assert (
        REGISTRY.get_sample_value("http_requests_in_flight", {"service": service}) == 0
    )


def test_environment_settings_are_honoured(monkeypatch):
    monkeypatch.setenv("VANTAGE_SERVICE_NAME", "env-svc")
    monkeypatch.setenv("VANTAGE_USE_GRPC", "false")
    monkeypatch.setenv("VANTAGE_OTEL_HTTP_ENDPOINT", "http://collector:4318")
    config = Vantage.from_env().config
    assert config.use_grpc is False
    assert config.otel_http == "http://collector:4318"


def test_http_exporter_targets_traces_path():
    from vantage_py.core import _http_traces_url

    expected = "http://c:4318/v1/traces"
    assert _http_traces_url("http://c:4318") == expected
    assert _http_traces_url("http://c:4318/") == expected
    assert _http_traces_url(expected) == expected


def test_db_metrics_use_service_name():
    Vantage("db-svc")
    with pytest.raises(ValueError):
        with trace_db("DELETE", table="t"):
            raise ValueError("nope")
    labels = {"operation": "DELETE", "service": "db-svc"}
    assert REGISTRY.get_sample_value("db_errors_total", labels) == 1


def test_unsupported_app_is_rejected():
    with pytest.raises(TypeError):
        Vantage("bad").instrument(object())


@pytest.mark.parametrize("framework", ["fastapi", "flask"])
def test_unknown_methods_share_one_series(framework):
    service = f"methods-{framework}"
    if framework == "fastapi":
        app = FastAPI()
        Vantage(service).instrument(app)
        client = TestClient(app)
        send = client.request
    else:
        flask = pytest.importorskip("flask")
        app = flask.Flask(__name__)
        Vantage(service).instrument(app)
        client = app.test_client()

        def send(method, path):
            return client.open(path, method=method)

    for index in range(5):
        send(f"MADEUP{index}", "/nope")
    send("GET", "/nope")

    assert requests_total("unmatched", service, "404", "_OTHER") == 5
    assert requests_total("unmatched", service, "404") == 1
    assert requests_total("unmatched", service, "404", "MADEUP0") is None


def test_mount_parameters_stay_templates():
    leaf = Starlette(
        routes=[Route("/x/{item}", lambda request: PlainTextResponse("ok"))]
    )
    middle = Starlette()
    middle.mount("/teams/{team:int}", leaf)
    app = FastAPI()
    Vantage("mounts-svc").instrument(app)
    app.mount("/tenants/{tenant}", middle)
    app.mount("/static", leaf)
    client = TestClient(app)
    for index in range(3):
        client.get(f"/tenants/t{index}/teams/{index}/x/{index}")
    client.get("/static/x/1")
    # A value equal to a literal segment must not rewrite that segment.
    client.get("/tenants/tenants/teams/7/x/7")

    nested = "/tenants/{tenant}/teams/{team:int}/x/{item}"
    assert requests_total(nested, "mounts-svc") == 4
    assert requests_total("/static/x/{item}", "mounts-svc") == 1


def test_server_root_path_is_kept_before_mounts():
    sub = Starlette(routes=[Route("/x", lambda request: PlainTextResponse("ok"))])
    app = FastAPI()
    Vantage("rootpath-svc").instrument(app)
    app.mount("/tenants/{tenant}", sub)
    client = TestClient(app, root_path="/proxy")
    assert client.get("/proxy/tenants/42/x").status_code == 200

    route = "/proxy/tenants/{tenant}/x"
    assert requests_total(route, "rootpath-svc") == 1


@pytest.mark.parametrize(
    "prefix, label",
    [("/fixed", "/fixed"), ("/org/{org}", "/{mount}")],
)
def test_instrumented_sub_application_labels(prefix, label):
    service = f"subapp-{prefix}"
    leaf = Starlette(routes=[Route("/x", lambda request: PlainTextResponse("ok"))])
    sub = FastAPI()
    Vantage(service).instrument(sub)
    sub.mount("/deep/{deep}", leaf)

    @sub.get("/items/{item}")
    def item(item: str):
        return {}

    outer = Starlette()
    outer.mount(prefix, sub)
    client = TestClient(outer)
    base = prefix.replace("{org}", "acme")
    assert client.get(f"{base}/items/1").status_code == 200
    assert client.get(f"{base}/deep/9/x").status_code == 200

    assert requests_total(f"{label}/items/{{item}}", service) == 1
    assert requests_total(f"{label}/deep/{{deep}}/x", service) == 1


def test_warning_level_is_written_as_warn(fluentd):
    port, records = fluentd
    vantage = Vantage("levels-svc", fluentd_host="127.0.0.1", fluentd_port=port)
    vantage.get_logger("x").warning("careful")
    _, record = wait_for(records, "careful")
    vantage.shutdown()
    assert record["level"] == "warn"
