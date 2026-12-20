"""Request and response shapes.

Requests use extra="forbid": an unknown field (e.g. "role") is rejected,
not silently ignored. Responses list exactly the fields each role may see.
"""

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class Identity(BaseModel):
    id: str
    role: str
