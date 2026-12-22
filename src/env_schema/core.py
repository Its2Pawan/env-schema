"""Core implementation of env-schema.

Stdlib only, Python >= 3.9.

Precedence (highest first) in :meth:`Schema.load`:

1. ``environ`` mapping (defaults to ``os.environ``)
2. values from the ``.env`` file (``env_file=...``)
3. the field's ``default``

Pass ``env_file_overrides=True`` to flip 1 and 2.

Secret safety: error messages never contain raw values (secret or not),
and ``repr``/``str`` of :class:`Config` mask fields marked ``secret=True``.
"""

from __future__ import annotations

import copy
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Union
from urllib.parse import urlparse

__all__ = [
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

MASK = "***"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_EXPAND_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_TRUE = {"1", "true", "yes", "on", "y", "t"}
_FALSE = {"0", "false", "no", "off", "n", "f"}


def mask_value(value: Any) -> str:
    """Return a masked placeholder for a secret value.

    ``None`` and empty values mask to ``""`` so "not set" stays visible;
    anything else masks to ``"***"`` (length is never revealed).
    """
    if value is None or value == "" or value == []:
        return ""
    return MASK


@dataclass(frozen=True)
class FieldError:
    """One validation problem. Never carries the raw value."""

    field: str
    message: str

    def __str__(self) -> str:
        return "%s: %s" % (self.field, self.message)


class ValidationError(ValueError):
    """Raised when one or more fields fail validation (collect-all)."""

    def __init__(self, errors: Sequence[FieldError]) -> None:
        self.errors: List[FieldError] = list(errors)
        lines = ["Environment validation failed (%d error(s)):" % len(self.errors)]
        lines.extend("  - %s" % e for e in self.errors)
        super().__init__("\n".join(lines))


class ParseError(ValueError):
    """Raised for a malformed .env line. Message holds the line number
    only, never the line content (it may contain a secret)."""


# --------------------------------------------------------------------------
# .env parsing
# --------------------------------------------------------------------------

def _expand(value: str, context: Mapping[str, str]) -> str:
    def repl(match: "re.Match[str]") -> str:
        return context.get(match.group(1), "")

    return _EXPAND_RE.sub(repl, value)


def _strip_inline_comment(value: str) -> str:
    # Unquoted values: " #..." starts a comment.
    idx = value.find(" #")
    if idx != -1:
        return value[:idx].rstrip()
    return value


def parse_env_text(
    text: str, environ: Optional[Mapping[str, str]] = None
) -> Dict[str, str]:
    """Parse ``.env`` content into a dict of strings.

    Supported syntax:

    - ``KEY=value`` lines, blank lines and ``# comment`` lines
    - optional ``export `` prefix
    - single-quoted values (literal, no expansion, no escapes)
    - double-quoted values (``\\n``, ``\\t``, ``\\"``, ``\\\\`` escapes,
      ``${VAR}`` expansion, and multiline values: the value may span
      lines until the closing quote)
    - unquoted values with trailing `` # comment`` stripped
    - ``${VAR}`` expansion in unquoted/double-quoted values, resolved
      from earlier keys in the file first, then ``environ``
      (defaults to ``os.environ``); unknown names expand to ``""``
    - a key with no ``=`` (``KEY`` alone) means an empty string

    Raises :class:`ParseError` (line number only) for malformed lines.
    """
    base: Mapping[str, str] = os.environ if environ is None else environ
    result: Dict[str, str] = {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        lineno = i + 1
        raw = lines[i]
        i += 1
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        if "=" not in line:
            key = line.strip()
            if not _KEY_RE.match(key):
                raise ParseError("Invalid .env line %d" % lineno)
            result[key] = ""
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if not _KEY_RE.match(key):
            raise ParseError("Invalid .env key on line %d" % lineno)
        value = value.strip()
        context = dict(base)
        context.update(result)

        if value.startswith("'"):
            end = value.find("'", 1)
            if end == -1:
                raise ParseError("Unterminated quoted value on line %d" % lineno)
            result[key] = value[1:end]
        elif value.startswith('"'):
            buf = value[1:]
            # Multiline double-quoted value: keep consuming lines.
            while True:
                end = _find_closing_quote(buf)
                if end != -1:
                    buf = buf[:end]
                    break
                if i >= len(lines):
                    raise ParseError(
                        "Unterminated quoted value on line %d" % lineno
                    )
                buf += "\n" + lines[i]
                i += 1
            buf = (
                buf.replace("\\n", "\n")
                .replace("\\t", "\t")
                .replace('\\"', '"')
                .replace("\\\\", "\\")
            )
            result[key] = _expand(buf, context)
        else:
            value = _strip_inline_comment(value)
            result[key] = _expand(value, context)
    return result


def _find_closing_quote(buf: str) -> int:
    idx = 0
    while True:
        idx = buf.find('"', idx)
        if idx == -1:
            return -1
        if idx == 0 or buf[idx - 1] != "\\":
            return idx
        idx += 1


def parse_env_file(
    path: Union[str, "os.PathLike[str]"],
    environ: Optional[Mapping[str, str]] = None,
) -> Dict[str, str]:
    """Read and parse a ``.env`` file. See :func:`parse_env_text`."""
    return parse_env_text(Path(path).read_text(encoding="utf-8"), environ=environ)


# --------------------------------------------------------------------------
# Fields
# --------------------------------------------------------------------------

class Field:
    """Base field. Subclasses convert + validate a raw string."""

    type_name = "str"
    example = "value"

    def __init__(
        self,
        required: bool = False,
        default: Any = None,
        choices: Optional[Iterable[Any]] = None,
        secret: bool = False,
        description: str = "",
    ) -> None:
        self.required = required
        self.default = default
        self.choices = list(choices) if choices is not None else None
        self.secret = secret
        self.description = description

    def convert(self, raw: str) -> Any:  # pragma: no cover - overridden
        return raw

    def validate_default(self, value: Any) -> Any:
        """Validate an already-typed default by round-tripping checks."""
        return value

    def _check_choices(self, value: Any) -> None:
        if self.choices is not None and value not in self.choices:
            raise ValueError(
                "must be one of: %s" % ", ".join(str(c) for c in self.choices)
            )

    def process(self, raw: Optional[str]) -> Any:
        """Convert a raw string (or None if missing) to the typed value.

        Raises ValueError with a value-free message on failure.
        """
        if raw is None or raw == "":
            if self.default is not None:
                value = copy.deepcopy(self.default)
                if isinstance(value, str) and self.type_name != "str":
                    value = self.convert(value)
                value = self.validate_default(value)
                self._check_choices(value)
                return value
            if self.required:
                raise ValueError("is required but not set")
            return None
        value = self.convert(raw)
        self._check_choices(value)
        return value


class StringField(Field):
    type_name = "str"
    example = "hello"

    def __init__(
        self,
        *args: Any,
        pattern: Optional[str] = None,
        min_length: Optional[int] = None,
        max_length: Optional[int] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.pattern = pattern
        self.min_length = min_length
        self.max_length = max_length

    def convert(self, raw: str) -> str:
        return self.validate_default(raw)

    def validate_default(self, value: Any) -> str:
        text = str(value)
        if self.min_length is not None and len(text) < self.min_length:
            raise ValueError("must be at least %d characters" % self.min_length)
        if self.max_length is not None and len(text) > self.max_length:
            raise ValueError("must be at most %d characters" % self.max_length)
        if self.pattern is not None and not re.search(self.pattern, text):
            raise ValueError("does not match pattern %s" % self.pattern)
        return text


# Friendly alias matching the documented API.
Str = StringField


class _NumericField(Field):
    def __init__(
        self,
        *args: Any,
        min: Optional[float] = None,
        max: Optional[float] = None,
        min_value: Optional[float] = None,
        max_value: Optional[float] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.min_value = min if min is not None else min_value
        self.max_value = max if max is not None else max_value

    def validate_default(self, value: Any) -> Any:
        if self.min_value is not None and value < self.min_value:
            raise ValueError("must be >= %s" % self.min_value)
        if self.max_value is not None and value > self.max_value:
            raise ValueError("must be <= %s" % self.max_value)
        return value


class IntField(_NumericField):
    type_name = "int"
    example = "42"

    def convert(self, raw: str) -> int:
        try:
            value = int(raw.strip(), 10)
        except ValueError:
            raise ValueError("must be an integer") from None
        return self.validate_default(value)

    def validate_default(self, value: Any) -> int:
        return int(super().validate_default(value))


Int = IntField


class FloatField(_NumericField):
    type_name = "float"
    example = "3.14"

    def convert(self, raw: str) -> float:
        try:
            value = float(raw.strip())
        except ValueError:
            raise ValueError("must be a number") from None
        return self.validate_default(value)

    def validate_default(self, value: Any) -> float:
        return float(super().validate_default(value))


Float = FloatField


class BoolField(Field):
    type_name = "bool"
    example = "true"

    def convert(self, raw: str) -> bool:
        lowered = raw.strip().lower()
        if lowered in _TRUE:
            return True
        if lowered in _FALSE:
            return False
        raise ValueError("must be a boolean (true/false/1/0/yes/no/on/off)")

    def validate_default(self, value: Any) -> bool:
        if isinstance(value, str):
            return self.convert(value)
        return bool(value)


Bool = BoolField


class ListField(Field):
    """Comma-separated list, e.g. ``ALLOWED_HOSTS=a.com,b.com``."""

    type_name = "list"
    example = "a,b,c"

    def __init__(
        self,
        *args: Any,
        item_type: type = str,
        separator: str = ",",
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        if item_type not in (str, int, float):
            raise ValueError("item_type must be str, int or float")
        self.item_type = item_type
        self.separator = separator

    def convert(self, raw: str) -> List[Any]:
        parts = [p.strip() for p in raw.split(self.separator)]
        parts = [p for p in parts if p != ""]
        return self._convert_items(parts)

    def _convert_items(self, parts: Sequence[Any]) -> List[Any]:
        out: List[Any] = []
        for part in parts:
            try:
                out.append(self.item_type(part))
            except (TypeError, ValueError):
                raise ValueError(
                    "every item must be of type %s" % self.item_type.__name__
                ) from None
        return out

    def validate_default(self, value: Any) -> List[Any]:
        if isinstance(value, str):
            return self.convert(value)
        return self._convert_items(list(value))


class UrlField(StringField):
    type_name = "url"
    example = "https://example.com"

    def __init__(
        self,
        *args: Any,
        schemes: Optional[Iterable[str]] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.schemes = [s.lower() for s in schemes] if schemes else None

    def validate_default(self, value: Any) -> str:
        text = super().validate_default(value)
        parsed = urlparse(text)
        if not parsed.scheme or not parsed.netloc:
            raise ValueError("must be a valid URL with scheme and host")
        if self.schemes is not None and parsed.scheme.lower() not in self.schemes:
            raise ValueError(
                "URL scheme must be one of: %s" % ", ".join(self.schemes)
            )
        return text


Url = UrlField


class EmailField(StringField):
    type_name = "email"
    example = "you@example.com"

    def validate_default(self, value: Any) -> str:
        text = super().validate_default(value)
        if not _EMAIL_RE.match(text):
            raise ValueError("must be a valid email address")
        return text


Email = EmailField


class PortField(IntField):
    """TCP/UDP port, 1-65535 by default (pass min=0 to allow ephemeral)."""

    type_name = "port"
    example = "8000"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("min", 1)
        kwargs.setdefault("max", 65535)
        super().__init__(*args, **kwargs)


Port = PortField


# --------------------------------------------------------------------------
# Config + Schema
# --------------------------------------------------------------------------

class Config:
    """Typed, attribute-accessible validated configuration.

    ``repr``/``str`` mask secret fields. Use ``as_dict(mask_secrets=True)``
    for logs; plain ``as_dict()`` returns real values for your app code.
    """

    def __init__(
        self, values: Mapping[str, Any], secret_keys: Iterable[str] = ()
    ) -> None:
        object.__setattr__(self, "_values", dict(values))
        object.__setattr__(self, "_secret_keys", frozenset(secret_keys))

    def __getattr__(self, name: str) -> Any:
        try:
            return object.__getattribute__(self, "_values")[name]
        except KeyError:
            raise AttributeError(
                "No config field %r (fields: %s)"
                % (name, ", ".join(sorted(self._values)))
            ) from None

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError("Config is read-only")

    def __getitem__(self, key: str) -> Any:
        return self._values[key]

    def __contains__(self, key: str) -> bool:
        return key in self._values

    def __iter__(self):  # type: ignore[no-untyped-def]
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def get(self, key: str, default: Any = None) -> Any:
        return self._values.get(key, default)

    def keys(self):  # type: ignore[no-untyped-def]
        return self._values.keys()

    def items(self):  # type: ignore[no-untyped-def]
        return self._values.items()

    def as_dict(self, mask_secrets: bool = False) -> Dict[str, Any]:
        if not mask_secrets:
            return dict(self._values)
        return {
            k: (mask_value(v) if k in self._secret_keys else v)
            for k, v in self._values.items()
        }

    def __repr__(self) -> str:
        safe = self.as_dict(mask_secrets=True)
        body = ", ".join("%s=%r" % (k, safe[k]) for k in sorted(safe))
        return "Config(%s)" % body

    __str__ = __repr__


class Schema:
    """A set of named fields that validates environment values.

    >>> schema = Schema({"PORT": Port(default=8000)})
    >>> schema.load(environ={}).PORT
    8000
    """

    def __init__(
        self, fields: Optional[Mapping[str, Field]] = None, strict: bool = False
    ) -> None:
        self.fields: Dict[str, Field] = dict(fields or {})
        for name, field in self.fields.items():
            if not _KEY_RE.match(name):
                raise ValueError("Invalid field name: %r" % name)
            if not isinstance(field, Field):
                raise TypeError("Field %r is not a Field instance" % name)
        self.strict = strict

    # -- fluent builder ----------------------------------------------------
    def add(self, name: str, field: Field) -> "Schema":
        if not _KEY_RE.match(name):
            raise ValueError("Invalid field name: %r" % name)
        self.fields[name] = field
        return self

    def str(self, name: str, **kw: Any) -> "Schema":
        return self.add(name, StringField(**kw))

    def int(self, name: str, **kw: Any) -> "Schema":
        return self.add(name, IntField(**kw))

    def float(self, name: str, **kw: Any) -> "Schema":
        return self.add(name, FloatField(**kw))

    def bool(self, name: str, **kw: Any) -> "Schema":
        return self.add(name, BoolField(**kw))

    def list(self, name: str, **kw: Any) -> "Schema":
        return self.add(name, ListField(**kw))

    def url(self, name: str, **kw: Any) -> "Schema":
        return self.add(name, UrlField(**kw))

    def email(self, name: str, **kw: Any) -> "Schema":
        return self.add(name, EmailField(**kw))

    def port(self, name: str, **kw: Any) -> "Schema":
        return self.add(name, PortField(**kw))

    # -- loading / validation ---------------------------------------------
    def validate(self, values: Mapping[str, str]) -> Config:
        """Validate a raw string mapping; collect *all* errors."""
        errors: List[FieldError] = []
        out: Dict[str, Any] = {}
        for name, field in self.fields.items():
            try:
                out[name] = field.process(values.get(name))
            except ValueError as exc:
                errors.append(FieldError(name, str(exc)))
        if self.strict:
            for key in sorted(set(values) - set(self.fields)):
                errors.append(FieldError(key, "unknown field (strict mode)"))
        if errors:
            raise ValidationError(errors)
        secrets = [n for n, f in self.fields.items() if f.secret]
        return Config(out, secret_keys=secrets)

    def load(
        self,
        env_file: Optional[Union[str, "os.PathLike[str]"]] = None,
        environ: Optional[Mapping[str, str]] = None,
        env_file_overrides: bool = False,
    ) -> Config:
        """Load from ``environ`` (default ``os.environ``) and a .env file.

        Precedence: environ > .env file > field default.
        With ``env_file_overrides=True``: .env file > environ > default.
        A missing ``env_file`` raises ``FileNotFoundError`` (fail loud,
        never silently run with the wrong config).
        """
        env_values: Dict[str, str] = dict(os.environ if environ is None else environ)
        file_values: Dict[str, str] = {}
        if env_file is not None:
            file_values = parse_env_file(env_file, environ=env_values)
        if env_file_overrides:
            merged = dict(env_values)
            merged.update(file_values)
        else:
            merged = dict(file_values)
            merged.update(env_values)
        # Only schema keys are considered, so unrelated os.environ entries
        # never trip strict mode.
        scoped = {k: merged[k] for k in self.fields if k in merged}
        if self.strict and env_file is not None:
            for key in file_values:
                if key not in self.fields:
                    scoped[key] = file_values[key]
        return self.validate(scoped)

    # -- .env.example generation ------------------------------------------
    def to_env_example(self) -> str:
        """Render a documented ``.env.example`` from this schema.

        Secret fields get a ``<secret>`` placeholder, never a real value.
        """
        lines = [
            "# Generated by env-schema. Copy to .env and fill in real values.",
            "# Precedence: os.environ > .env file > schema default.",
            "",
        ]
        for name, field in self.fields.items():
            meta = [field.type_name]
            meta.append("required" if field.required else "optional")
            if field.secret:
                meta.append("secret")
            if field.choices is not None:
                meta.append("choices: %s" % "|".join(str(c) for c in field.choices))
            lines.append("# %s (%s)" % (name, ", ".join(meta)))
            if field.description:
                lines.append("# %s" % field.description)
            if field.secret:
                placeholder = "<secret>"
            elif field.default is not None:
                placeholder = _format_default(field.default)
            elif field.required:
                placeholder = field.example
            else:
                placeholder = ""
            lines.append("%s=%s" % (name, placeholder))
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    def write_env_example(
        self, path: Union[str, "os.PathLike[str]"] = ".env.example"
    ) -> Path:
        target = Path(path)
        target.write_text(self.to_env_example(), encoding="utf-8")
        return target


def _format_default(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return ",".join(str(v) for v in value)
    return str(value)


def load_env(
    schema: Schema,
    env_file: Optional[Union[str, "os.PathLike[str]"]] = None,
    environ: Optional[Mapping[str, str]] = None,
    env_file_overrides: bool = False,
) -> Config:
    """Functional shortcut for :meth:`Schema.load`."""
    return schema.load(
        env_file=env_file, environ=environ, env_file_overrides=env_file_overrides
    )
