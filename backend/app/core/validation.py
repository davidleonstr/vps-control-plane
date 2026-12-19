"""Strict request payload validation."""
from flask import request
from pydantic import BaseModel, ConfigDict, ValidationError

from .errors import ApiError

class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

def _parse(model: type[BaseModel], data) -> BaseModel:
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        field = ".".join(str(part) for part in first["loc"]) or "body"
        raise ApiError(422, "validation_error", f"{field}: {first['msg']}") from exc

def body(model: type[BaseModel]):
    if not request.is_json:
        raise ApiError(415, "unsupported_media_type", "Requests must be sent as application/json.")
    return _parse(model, request.get_json(silent=True))

def query(model: type[BaseModel]):
    return _parse(model, request.args.to_dict())
