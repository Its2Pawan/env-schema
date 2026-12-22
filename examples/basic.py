"""Runnable example: python3 examples/basic.py (from the package root).

Uses an in-memory environ dict so it works without a real .env file.
In production: config = schema.load(env_file=".env")
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from env_schema import Bool, Email, ListField, Port, Schema, Str, Url  # noqa: E402

schema = Schema({
    "HOST": Str(default="0.0.0.0", description="Bind address"),
    "PORT": Port(default=8000),
    "DEBUG": Bool(default=False),
    "MODE": Str(choices=["dev", "staging", "prod"], default="dev"),
    "ALLOWED_HOSTS": ListField(default=["localhost"]),
    "DATABASE_URL": Url(required=True, secret=True),
    "ADMIN_EMAIL": Email(required=True),
    "API_KEY": Str(required=True, secret=True),
})


def main() -> None:
    config = schema.load(environ={
        "PORT": "9000",
        "DEBUG": "true",
        "ALLOWED_HOSTS": "example.com,www.example.com",
        "DATABASE_URL": "postgres://user:pass@db.internal:5432/app",
        "ADMIN_EMAIL": "admin@example.com",
        "API_KEY": "sk-live-do-not-print-me",
    })
    print("HOST           =", config.HOST)
    print("PORT           =", config.PORT, type(config.PORT).__name__)
    print("DEBUG          =", config.DEBUG)
    print("MODE           =", config.MODE)
    print("ALLOWED_HOSTS  =", config.ALLOWED_HOSTS)
    print("ADMIN_EMAIL    =", config.ADMIN_EMAIL)
    print("repr (masked)  =", repr(config))
    assert "do-not-print-me" not in repr(config)

    print("\n--- generated .env.example ---")
    print(schema.to_env_example())


if __name__ == "__main__":
    main()
