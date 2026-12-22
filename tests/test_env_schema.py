"""Tests for env-schema. Run: python3 -m unittest discover -s tests -v"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from env_schema import (  # noqa: E402
    Bool,
    Email,
    Float,
    Int,
    ListField,
    ParseError,
    Port,
    Schema,
    Str,
    Url,
    ValidationError,
    load_env,
    mask_value,
    parse_env_file,
    parse_env_text,
)

SECRET = "super-secret-value-123"


class ParserTests(unittest.TestCase):
    def test_basic_and_comments(self):
        values = parse_env_text("# hi\nHOST=localhost\n\nPORT=8000\n", environ={})
        self.assertEqual(values, {"HOST": "localhost", "PORT": "8000"})

    def test_export_prefix(self):
        self.assertEqual(parse_env_text("export A=1\n", environ={}), {"A": "1"})

    def test_single_quotes_are_literal(self):
        values = parse_env_text("A='$HOME # not comment'\n", environ={})
        self.assertEqual(values["A"], "$HOME # not comment")

    def test_double_quotes_escapes(self):
        values = parse_env_text('A="line1\\nline2\\t\\"q\\""\n', environ={})
        self.assertEqual(values["A"], 'line1\nline2\t"q"')

    def test_inline_comment_stripped_unquoted(self):
        values = parse_env_text("A=value # comment\nB=a#b\n", environ={})
        self.assertEqual(values["A"], "value")
        self.assertEqual(values["B"], "a#b")

    def test_multiline_double_quoted(self):
        text = 'KEY="-----BEGIN-----\nabc\ndef"\nNEXT=1\n'
        values = parse_env_text(text, environ={})
        self.assertEqual(values["KEY"], "-----BEGIN-----\nabc\ndef")
        self.assertEqual(values["NEXT"], "1")

    def test_variable_expansion(self):
        text = "BASE=/srv/app\nLOG=${BASE}/logs\nHOME_LOG=${HOME}/x\nMISSING=${NOPE}end\n"
        values = parse_env_text(text, environ={"HOME": "/home/pawan"})
        self.assertEqual(values["LOG"], "/srv/app/logs")
        self.assertEqual(values["HOME_LOG"], "/home/pawan/x")
        self.assertEqual(values["MISSING"], "end")

    def test_key_without_equals_is_empty(self):
        self.assertEqual(parse_env_text("EMPTY\n", environ={}), {"EMPTY": ""})

    def test_invalid_line_error_has_no_content(self):
        with self.assertRaises(ParseError) as ctx:
            parse_env_text("not a valid line %s\n" % SECRET, environ={})
        self.assertNotIn(SECRET, str(ctx.exception))

    def test_unterminated_quote_raises(self):
        with self.assertRaises(ParseError):
            parse_env_text('A="never closed\n', environ={})

    def test_parse_env_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text("A=1\n", encoding="utf-8")
            self.assertEqual(parse_env_file(path, environ={}), {"A": "1"})


class FieldTests(unittest.TestCase):
    def load(self, schema, values):
        return schema.validate(values)

    def test_types(self):
        schema = Schema({
            "S": Str(), "I": Int(), "F": Float(), "B": Bool(),
            "L": ListField(), "U": Url(), "E": Email(), "P": Port(),
        })
        cfg = self.load(schema, {
            "S": "x", "I": "-3", "F": "1.5", "B": "yes",
            "L": "a, b ,c", "U": "https://example.com/x",
            "E": "a@b.co", "P": "8080",
        })
        self.assertEqual(
            (cfg.S, cfg.I, cfg.F, cfg.B, cfg.L, cfg.P),
            ("x", -3, 1.5, True, ["a", "b", "c"], 8080),
        )

    def test_bool_variants(self):
        schema = Schema({"B": Bool()})
        for raw in ("true", "TRUE", "1", "on", "Yes"):
            self.assertTrue(self.load(schema, {"B": raw}).B, raw)
        for raw in ("false", "0", "off", "No"):
            self.assertFalse(self.load(schema, {"B": raw}).B, raw)
        with self.assertRaises(ValidationError):
            self.load(schema, {"B": "maybe"})

    def test_list_item_type(self):
        schema = Schema({"IDS": ListField(item_type=int)})
        self.assertEqual(self.load(schema, {"IDS": "1,2,3"}).IDS, [1, 2, 3])
        with self.assertRaises(ValidationError):
            self.load(schema, {"IDS": "1,nope"})

    def test_required_and_default_and_optional(self):
        schema = Schema({
            "REQ": Str(required=True),
            "DEF": Port(default=8000),
            "OPT": Str(),
        })
        cfg = self.load(schema, {"REQ": "v"})
        self.assertEqual(cfg.DEF, 8000)
        self.assertIsNone(cfg.OPT)
        with self.assertRaises(ValidationError):
            self.load(schema, {})
        with self.assertRaises(ValidationError):  # empty counts as missing
            self.load(schema, {"REQ": ""})

    def test_choices_pattern_min_max(self):
        schema = Schema({
            "MODE": Str(choices=["dev", "prod"], default="dev"),
            "CODE": Str(pattern=r"^[A-Z]{3}$"),
            "N": Int(min=1, max=10),
            "R": Float(min_value=0.0, max_value=1.0),
        })
        cfg = self.load(schema, {"CODE": "ABC", "N": "5", "R": "0.5"})
        self.assertEqual(cfg.MODE, "dev")
        for bad in ({"MODE": "stage"}, {"CODE": "ab"}, {"N": "0"},
                    {"N": "11"}, {"R": "1.5"}, {"N": "five"}):
            with self.assertRaises(ValidationError, msg=str(bad)):
                self.load(schema, bad)

    def test_port_range(self):
        schema = Schema({"P": Port()})
        for bad in ("0", "65536", "-1", "http"):
            with self.assertRaises(ValidationError, msg=bad):
                self.load(schema, {"P": bad})
        self.assertEqual(self.load(schema, {"P": "65535"}).P, 65535)

    def test_url_and_email_validation(self):
        schema = Schema({"U": Url(schemes=["https"]), "E": Email()})
        self.load(schema, {"U": "https://example.com", "E": "a@b.co"})
        for bad in ({"U": "example.com"}, {"U": "http://example.com"},
                    {"E": "not-an-email"}, {"E": "a@b"}):
            with self.assertRaises(ValidationError, msg=str(bad)):
                self.load(schema, bad)

    def test_collect_all_errors_with_field_names(self):
        schema = Schema({
            "A": Int(required=True), "B": Port(required=True),
            "C": Email(required=True),
        })
        with self.assertRaises(ValidationError) as ctx:
            self.load(schema, {"A": "x", "B": "99999"})
        fields = {e.field for e in ctx.exception.errors}
        self.assertEqual(fields, {"A", "B", "C"})
        self.assertEqual(len(ctx.exception.errors), 3)

    def test_secret_never_in_error_or_repr(self):
        schema = Schema({
            "TOKEN": Str(required=True, secret=True, pattern=r"^ok-"),
            "DB": Url(required=True, secret=True),
        })
        with self.assertRaises(ValidationError) as ctx:
            self.load(schema, {"TOKEN": SECRET, "DB": SECRET})
        self.assertNotIn(SECRET, str(ctx.exception))
        cfg = self.load(schema, {"TOKEN": "ok-" + SECRET,
                                  "DB": "postgres://u:p@host/db"})
        self.assertNotIn(SECRET, repr(cfg))
        self.assertNotIn(SECRET, str(cfg))
        self.assertIn("***", repr(cfg))
        self.assertEqual(cfg.as_dict(mask_secrets=True)["TOKEN"], "***")
        self.assertEqual(cfg.TOKEN, "ok-" + SECRET)  # real value for app

    def test_mask_value_helper(self):
        self.assertEqual(mask_value(SECRET), "***")
        self.assertEqual(mask_value(""), "")
        self.assertEqual(mask_value(None), "")

    def test_mutable_default_not_shared(self):
        schema = Schema({"L": ListField(default=["a"])})
        first = self.load(schema, {})
        first.L.append("b")
        self.assertEqual(self.load(schema, {}).L, ["a"])

    def test_fluent_builder(self):
        schema = Schema().str("HOST", default="0.0.0.0").port("PORT", default=80)
        cfg = schema.validate({})
        self.assertEqual((cfg.HOST, cfg.PORT), ("0.0.0.0", 80))

    def test_strict_mode(self):
        schema = Schema({"A": Str()}, strict=True)
        with self.assertRaises(ValidationError):
            schema.validate({"A": "1", "EXTRA": "2"})


class LoadTests(unittest.TestCase):
    def test_precedence_environ_over_file_over_default(self):
        schema = Schema({"HOST": Str(default="default-host"),
                         "PORT": Port(default=8000)})
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text("HOST=file-host\nPORT=9000\n", encoding="utf-8")
            cfg = schema.load(env_file=env_file, environ={"HOST": "env-host"})
            self.assertEqual(cfg.HOST, "env-host")   # environ wins
            self.assertEqual(cfg.PORT, 9000)          # file beats default
            cfg2 = schema.load(env_file=env_file, environ={})
            self.assertEqual(cfg2.HOST, "file-host")
            cfg3 = schema.load(env_file=env_file, environ={"HOST": "env-host"},
                               env_file_overrides=True)
            self.assertEqual(cfg3.HOST, "file-host")  # flipped precedence
        self.assertEqual(schema.load(environ={}).HOST, "default-host")

    def test_load_env_helper_and_os_environ_default(self):
        schema = Schema({"ENV_SCHEMA_TEST_X": Str(default="d")})
        self.assertEqual(load_env(schema, environ={"ENV_SCHEMA_TEST_X": "v"})
                         .ENV_SCHEMA_TEST_X, "v")
        os.environ["ENV_SCHEMA_TEST_X"] = "from-os"
        try:
            self.assertEqual(schema.load().ENV_SCHEMA_TEST_X, "from-os")
        finally:
            del os.environ["ENV_SCHEMA_TEST_X"]

    def test_missing_env_file_fails_loud(self):
        with self.assertRaises(FileNotFoundError):
            Schema({"A": Str()}).load(env_file="/nonexistent/.env", environ={})

    def test_config_access_patterns(self):
        cfg = Schema({"A": Str(default="1")}).validate({})
        self.assertEqual(cfg["A"], "1")
        self.assertIn("A", cfg)
        self.assertEqual(cfg.get("NOPE", "fallback"), "fallback")
        self.assertEqual(list(cfg.keys()), ["A"])
        with self.assertRaises(AttributeError):
            cfg.A = "2"
        with self.assertRaises(AttributeError):
            _ = cfg.MISSING


class ExampleGenerationTests(unittest.TestCase):
    def test_to_env_example(self):
        schema = Schema({
            "HOST": Str(default="0.0.0.0", description="Bind address"),
            "PORT": Port(default=8000),
            "MODE": Str(choices=["dev", "prod"], default="dev"),
            "API_KEY": Str(required=True, secret=True),
            "DEBUG": Bool(default=False),
        })
        text = schema.to_env_example()
        self.assertIn("HOST=0.0.0.0", text)
        self.assertIn("PORT=8000", text)
        self.assertIn("choices: dev|prod", text)
        self.assertIn("API_KEY=<secret>", text)
        self.assertIn("DEBUG=false", text)
        self.assertIn("# Bind address", text)
        # Generated example (minus secret placeholder) parses back cleanly.
        parsed = parse_env_text(text, environ={})
        self.assertEqual(parsed["HOST"], "0.0.0.0")

    def test_write_env_example(self):
        schema = Schema({"A": Str(default="1")})
        with tempfile.TemporaryDirectory() as tmp:
            path = schema.write_env_example(Path(tmp) / ".env.example")
            self.assertTrue(path.exists())
            self.assertIn("A=1", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
