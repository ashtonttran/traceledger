"""Bounded UAT definitions and neutral outcomes; no financial implementation imports."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator


class DefinitionError(ValueError):
    pass


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    kind: Literal["BROWSER", "SQL"]
    action: str = Field(min_length=1, max_length=60)
    inputs: dict[str, str] = Field(default_factory=dict, max_length=12)
    expected: JsonValue


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    adapter: str = Field(default="o2c-ui-v1", pattern=r"^[a-z0-9-]{1,40}$")
    fixture_policy: Literal["OPEN", "CLOSED"] = "OPEN"
    steps: list[Step] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def bounded_values(self):
        import json

        if len(json.dumps(self.model_dump())) > 30000:
            raise ValueError("Definition exceeds 30 KB")
        return self


REFERENCE = re.compile(r"\{\{([a-z_]+)\}\}")


def resolve(inputs, context):
    result = {}
    for key, value in inputs.items():

        def substitute(match):
            if match[1] not in context:
                raise DefinitionError(f"Missing captured identifier: {match[1]}")
            return str(context[match[1]])

        result[key] = REFERENCE.sub(substitute, value)
    return result


def same(expected, actual):
    """Typed JSON equality; money is a canonical decimal string, never a float."""
    if type(expected) is not type(actual):
        return False
    if isinstance(expected, dict):
        return expected.keys() == actual.keys() and all(
            same(v, actual[k]) for k, v in expected.items()
        )
    if isinstance(expected, list):
        return len(expected) == len(actual) and all(
            same(a, b) for a, b in zip(expected, actual, strict=True)
        )
    return expected == actual
