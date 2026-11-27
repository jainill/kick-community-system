from backend.app.main import app

schema = app.openapi()
paths = schema.get("paths", {})

required = {
    "/kick/integration/status",
    "/kick/integration/authorize",
    "/kick/integration/callback",
    "/kick/integration/disconnect",
}

print("\n=== KICK OAUTH ENDPOINTS ===")

for path in sorted(required):
    if path in paths:
        methods = ", ".join(
            method.upper()
            for method in paths[path]
            if method.lower() in {"get", "post", "patch", "delete"}
        )
        print(f"FOUND: {methods} {path}")
    else:
        print(f"MISSING: {path}")

if required.issubset(paths):
    print("\nSUCCESS: All Kick OAuth endpoints are available.")
else:
    print("\nKick OAuth endpoints require further investigation.")
