"""env-schema: .env validation and typed config (stdlib only).

Quickstart::

    from env_schema import Schema, Str, Port, Bool, Url

    schema = Schema({
        "HOST": Str(default="0.0.0.0"),
        "PORT": Port(default=8000),
        "DEBUG": Bool(default=False),
        "DATABASE_URL": Url(required=True, secret=True),
    })
    config = schema.load(env_file=".env")   # os.environ > .env > default
    print(config.PORT, config["HOST"])
    print(repr(config))  # secrets are masked
"""

from .core import (
    Bool,
    BoolField,
    Config,
    Email,
    EmailField,
    Field,
    FieldError,
    Float,
    FloatField,
    Int,
    IntField,
    ListField,
    ParseError,
    Port,
    PortField,
    Schema,
    Str,
    StringField,
    Url,
    UrlField,
    ValidationError,
    load_env,
    mask_value,
    parse_env_file,
    parse_env_text,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "Schema",
    "Config",
    "Field",
    "Str",
    "StringField",
    "Int",
    "IntField",
    "Float",
    "FloatField",
    "Bool",
    "BoolField",
    "ListField",
    "Url",
    "UrlField",
    "Email",
    "EmailField",
    "Port",
    "PortField",
    "ValidationError",
    "FieldError",
    "ParseError",
    "parse_env_file",
    "parse_env_text",
    "load_env",
    "mask_value",
]
