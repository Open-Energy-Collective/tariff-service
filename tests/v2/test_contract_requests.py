"""The service holds to the contract: the same operations, and a valid answer to each (#154)."""

import re

import schemathesis
from hypothesis import HealthCheck, Phase, settings
from schemathesis.checks import not_a_server_error
from schemathesis.specs.openapi.checks import (
    content_type_conformance,
    response_schema_conformance,
    status_code_conformance,
)

from app.main import app
from app.v2.generated.models import Tariff

contract = schemathesis.openapi.from_path("docs/spec/openapi.yaml")
CHECKS = [not_a_server_error, status_code_conformance, content_type_conformance,
          response_schema_conformance]  # fmt: skip
OPERATIONS = {
    (method.upper(), path)
    for path, methods in contract.raw_schema["paths"].items()
    for method in methods
}


def test_the_routes_are_the_contracts_operations():
    served = {
        (method, route.path)
        for route in app.routes
        if route.path.startswith("/api/v2")
        for method in route.methods - {"HEAD"}
    }
    assert served == OPERATIONS


def test_each_route_has_the_contracts_parameters():
    for route in app.routes:
        if not route.path.startswith("/api/v2"):
            continue
        names = {p.alias for p in (*route.dependant.path_params, *route.dependant.query_params)}
        operation = contract[route.path]["GET"].definition.raw
        refs = [p.get("$ref", "").rsplit("/", 1)[-1] for p in operation.get("parameters", [])]
        shared = contract.raw_schema["components"]["parameters"]
        expected = {shared[r]["name"] for r in refs if r}
        expected |= {p["name"] for p in operation.get("parameters", []) if "name" in p}
        assert names == expected, route.path


@contract.parametrize()
@settings(
    max_examples=25, derandomize=True, deadline=None, database=None,
    phases=[Phase.explicit, Phase.generate],
    suppress_health_check=list(HealthCheck),
)  # fmt: skip
def test_generated_requests_get_a_valid_answer(case, client):
    response = case.call(app=app, session=None, base_url="http://testserver")
    case.validate_response(response, checks=CHECKS)


INSTANTS = ("2027-01-13T17:00:00", "2027-01-16T12:00:00", "2026-07-15T02:00:00")


def _answers(client, dnsp: str):
    """(path template, body) of every 200 for one distributor's tariffs."""
    calculate = "/api/v2/calculate"
    for summary in client.get(f"/api/v2/tariffs/{dnsp}").json():
        code = summary["code"]
        query = f"dnsp={dnsp}&code={code}"
        detail = "/api/v2/tariffs/{dnsp}/{code}"
        urls = [(detail, f"/api/v2/tariffs/{dnsp}/{code}"),
                (f"{detail}/history", f"/api/v2/tariffs/{dnsp}/{code}/history"),
                (f"{calculate}/demand-cost",
                 f"{calculate}/demand-cost?{query}&peak_demand=4.5"),
                (f"{calculate}/demand-windows",
                 f"{calculate}/demand-windows?{query}&start=2026-09-20T00:00:00Z"
                 "&end=2026-10-18T00:00:00Z")]  # fmt: skip
        urls += [(f"{calculate}/applied-tariff",
                  f"{calculate}/applied-tariff?{query}&datetime={at}")
                 for at in INSTANTS]  # fmt: skip
        for template, url in urls:
            response = client.get(url)
            if "demand-cost" in url and response.status_code == 400:
                continue
            assert response.status_code == 200, f"{url}: {response.text}"
            yield template, url, response.json()


def test_every_tariff_gets_valid_answers(client):
    """Generated requests seldom name a real tariff, so this asks about each one."""
    import jsonschema_rs

    raw = contract.raw_schema
    validators = {
        path: jsonschema_rs.Draft202012Validator(
            {**methods["get"]["responses"]["200"]["content"]["application/json"]["schema"],
             "components": raw["components"]},
            validate_formats=True,
        )
        for path, methods in raw["paths"].items()
    }  # fmt: skip
    checked = 0
    for dnsp in client.get("/api/v2/dnsps").json():
        for template, url, body in _answers(client, dnsp["code"]):
            assert [e.message for e in validators[template].iter_errors(body)] == [], url
            checked += 1
    assert checked > 800


def test_times_are_answered_with_an_offset(client):
    body = client.get(
        "/api/v2/calculate/demand-windows?dnsp=sapn&code=MBTOUD"
        "&start=2027-01-13T00:00:00Z&end=2027-01-14T00:00:00Z"
    ).text
    times = re.findall(r'"(\d{4}-\d\d-\d\dT[^"]*)"', body)
    assert times
    assert all(re.search(r"\+\d\d:\d\d$", time) for time in times)


def test_a_tariff_has_the_fields_of_the_contract_and_no_other(client):
    assert client.get("/api/v2/tariffs/sapn/RTOU").json().keys() == Tariff.model_fields.keys()


