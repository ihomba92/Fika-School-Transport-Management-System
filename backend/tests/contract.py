"""Checks answers against the shared contract, api/openapi.yaml.

The front end runs the same kind of check on its mock server
(frontend/src/services/contract.test.js), so both sides agree on every shape.
"""

from functools import cache
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

CONTRACT = Path(__file__).resolve().parents[2] / "api" / "openapi.yaml"


@cache
def _spec():
    spec = yaml.safe_load(CONTRACT.read_text())
    registry = Registry().with_resource(
        "fika", Resource.from_contents(spec, default_specification=DRAFT202012)
    )
    return spec, registry


def _escape(part):
    return part.replace("~", "~0").replace("/", "~1")


def assert_matches_contract(response, path, method="get"):
    """The response's status is in the contract for this endpoint, and its
    JSON body has the shape the contract gives for that status."""
    spec, registry = _spec()
    operation = spec["paths"][path][method]
    status = str(response.status_code)
    assert status in operation["responses"], (
        f"{method.upper()} {path} has no {status} in the contract"
    )
    content = operation["responses"][status].get("content", {})
    schema = content.get("application/json", {}).get("schema")
    if response.status_code == 204 or schema is None:
        return
    pointer = "/".join(
        _escape(p)
        for p in [
            "paths",
            path,
            method,
            "responses",
            status,
            "content",
            "application/json",
            "schema",
        ]
    )
    validator = Draft202012Validator({"$ref": f"fika#/{pointer}"}, registry=registry)
    errors = [
        f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}"
        for e in validator.iter_errors(response.get_json())
    ]
    assert not errors, f"{method.upper()} {path} {status} doesn't match the contract: {errors[:5]}"
