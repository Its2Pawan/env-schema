# env-schema v0.1.0 — Release Notes

First public release of **env-schema**: `.env` validation and typed config for Python, stdlib only, zero dependencies, Python >= 3.9.

## Features

- Declare a schema once and get a typed, read-only `Config` object (attribute and dict-style access).
- Field types: `Str`, `Int`, `Float`, `Bool`, `ListField`, `Url`, `Email`, `Port`, each with `required=`, `default=`, `choices=`, `secret=True`, and `description=`; plus a fluent builder (`Schema().str(...).port(...)`).
- Collect-all validation: every problem is reported at once with field names, never one at a time.
- Secret masking in `repr`/`str`, `config.as_dict(mask_secrets=True)`, validation errors, and parse errors (line number only, never line content).
- Precedence: `os.environ` > `.env` file > schema default (flip the first two with `env_file_overrides=True`); `strict=True` errors on unknown keys.
- `.env` parser: comments, `export`, inline comments, single/double quotes with escapes, `${VAR}` expansion, and multiline double-quoted values; also usable directly via `parse_env_text()` / `parse_env_file()`.
- Generate `.env.example` from the schema with `schema.write_env_example()` / `schema.to_env_example()`.
- Loading never mutates `os.environ`.

## Install

Registry (PyPI — use once v0.1.0 is published there):

```bash
pip install env-schema==0.1.0
```

Direct from Git (works before / without a PyPI release):

```bash
pip install "git+https://github.com/Its2Pawan/env-schema.git@v0.1.0"
# or, from a local clone:
git clone https://github.com/Its2Pawan/env-schema.git
cd env-schema
pip install .
```

## Honest limits

- This is a first `0.1.0` (alpha-classifier) release; the API may still change before `1.0.0`.
- `Email` and `Url` checks are shape checks (scheme + host / `name@host.tld`), not full RFC validation or deliverability checks.
- It is deliberately smaller than pydantic-settings / python-dotenv — no settings sources beyond environ + `.env`, no nested models. If you already use pydantic everywhere, keep using it.
- A missing `env_file` raises `FileNotFoundError` by design (fail loud instead of running with wrong config).

## Author

Built by **Pawan Kumar (Its2Pawan)**.

- GitHub: https://github.com/Its2Pawan
- HQ: https://its2pawan.github.io/its2pawan-hq/
- Portfolio: https://its2pawan.us.ci
- Sponsor: https://github.com/sponsors/ALLAY-XD-20

## License

MIT — see `LICENSE` in the repository.
