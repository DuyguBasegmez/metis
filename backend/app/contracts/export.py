"""Export the contract models as one JSON Schema for json-schema-to-typescript.

Usage: python -m app.contracts.export <output.json>
"""

import json
import sys

from pydantic.json_schema import models_json_schema

from app.contracts.models import EXPORTED


def _strip_property_titles(node):
    # Pydantic titles every property; json2ts would turn each into its own named type.
    if isinstance(node, dict):
        props = node.get("properties")
        if isinstance(props, dict):
            for prop in props.values():
                if isinstance(prop, dict):
                    prop.pop("title", None)
        for value in node.values():
            _strip_property_titles(value)
    elif isinstance(node, list):
        for item in node:
            _strip_property_titles(item)


def main() -> None:
    _, schema = models_json_schema(
        [(model, "serialization") for model in EXPORTED],
        title="MetisContracts",
    )
    _strip_property_titles(schema)
    out = sys.argv[1] if len(sys.argv) > 1 else "contracts.schema.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(schema, f, indent=2, ensure_ascii=False)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
