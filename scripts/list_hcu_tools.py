"""Print the live HCU MCP tool schemas from Linux or WSL."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from vera_cua.hcu_mcp import HCUClient


def main() -> int:
    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--binary",
        default=str(project_root / "artifacts" / "hcu" / "computer-use"),
    )
    args = parser.parse_args()
    with HCUClient(args.binary) as client:
        tools = client.list_tools()
    summary = []
    for tool in tools:
        schema = tool.get("inputSchema", {})
        variants = []
        for definition in schema.get("$defs", {}).values():
            for variant in definition.get("oneOf", []):
                value = variant.get("properties", {}).get("type", {}).get("const")
                if value:
                    variants.append(value)
        summary.append({
            "name": tool.get("name"),
            "title": tool.get("title"),
            "required": schema.get("required", []),
            "properties": sorted(schema.get("properties", {})),
            "action_types": sorted(set(variants)),
        })
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
