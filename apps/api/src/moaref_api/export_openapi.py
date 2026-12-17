"""Print the OpenAPI document (``python -m moaref_api.export_openapi > apps/api/openapi.json``).

The TypeScript client of the web apps is generated from it; CI diffs it against the last release.
"""

import json
import os
import sys


def main() -> None:
    for key, value in {
        "MOAREF_DATABASE_URL": "postgresql+asyncpg://openapi:openapi@localhost:5432/openapi",
        "MOAREF_OIDC_ISSUER": "https://core.resana.ai",
        "MOAREF_OIDC_JWKS_URL": "https://core.resana.ai/.well-known/jwks.json",
        "MOAREF_SECRET_KEY": "openapi-export-only-not-a-secret-000000",
        "MOAREF_PLATFORM_TOKEN_URL": "https://core.resana.ai/oauth/token",
    }.items():
        os.environ.setdefault(key, value)
    from moaref_api.main import create_app

    schema = create_app().openapi()
    json.dump(schema, sys.stdout, ensure_ascii=False, indent=2, sort_keys=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
