"""Export private lab templates locally. No remote operations or in-place updates."""

import json
from pathlib import Path

from holmes_research_mcp.policy import HOME, SERVERS, SITE, check_tree
from holmes_research_mcp.transport import assets, local_contract


def main():
    if not SITE or "handoff" in SITE:
        raise SystemExit("Only new sites without pinned deployment hashes can export templates.")
    check_tree(HOME)
    output = HOME / "new-host"
    output.mkdir(exist_ok=False)
    src, guide = assets()
    for rel, content in {
        "projects/research-handoff/README.md": guide,
        "projects/research-handoff/src/handoff.py": src,
        "docs/research-handoff.md": guide,
    }.items():
        dest = output / rel
        dest.parent.mkdir(exist_ok=True, parents=True)
        with dest.open("xb") as f:
            f.write(content)
    print("PRIVATE OUTPUT", Path(output))
    print(json.dumps(local_contract(next(iter(SERVERS)))["sha256"]))


if __name__ == "__main__":
    main()
