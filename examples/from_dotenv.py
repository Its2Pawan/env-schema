"""Runnable example: parse a .env text with expansion + multiline.

Run: python3 examples/from_dotenv.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from env_schema import Schema, Str, parse_env_text  # noqa: E402

DOTENV = """\
# app settings
export APP_HOME=/srv/myapp
LOG_DIR=${APP_HOME}/logs
GREETING="hello\\nworld"
PRIVATE_KEY="-----BEGIN-----
abc123
-----END-----"
"""

values = parse_env_text(DOTENV, environ={})
config = Schema({
    "APP_HOME": Str(required=True),
    "LOG_DIR": Str(required=True),
    "GREETING": Str(),
    "PRIVATE_KEY": Str(secret=True),
}).validate(values)

print("APP_HOME =", config.APP_HOME)
print("LOG_DIR  =", config.LOG_DIR)
print("GREETING =", repr(config.GREETING))
print("repr     =", repr(config))  # PRIVATE_KEY masked
assert "abc123" not in repr(config)
print("OK")
