"""Errors raised by the model clients in ai/. They never leave ai/: the fallback client turns
"every model failed" into the domain's DependencyUnavailableError.
"""

import json
from typing import Any


class ModelCallError(Exception):
    """One model call failed: network, quota, timeout, or output that is not what was asked for.

    `unavailable` means the model cannot be reached right now (quota used up, overloaded, down),
    so it is worth skipping for a while; a bad reply to one request is not.
    """

    def __init__(self, message: str, unavailable: bool = False) -> None:
        super().__init__(message)
        self.unavailable = unavailable


def parse_json_object(text: str | None, source: str) -> dict[str, Any]:
    """The model's JSON reply as a dict, or ModelCallError if it is not a JSON object."""
    try:
        value = json.loads(text or "")
    except json.JSONDecodeError as error:
        raise ModelCallError(f"{source}: reply is not valid JSON") from error
    if not isinstance(value, dict):
        raise ModelCallError(f"{source}: reply is JSON but not an object")
    return value
