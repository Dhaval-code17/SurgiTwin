"""Write the machine-readable API description (docs/openapi.json). Member 3 can feed it to an OpenAPI generator
to get a C# client, or just import it into Postman/Insomnia.   python scripts/export_openapi.py"""
import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from backend.app.main import app  # noqa: E402

out = os.path.join(ROOT, "docs", "openapi.json")
spec = app.openapi()
json.dump(spec, open(out, "w"), indent=2)
print(f"wrote {out}: {len(spec['paths'])} paths")
