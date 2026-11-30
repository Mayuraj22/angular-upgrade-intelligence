import argparse
import json
import sys

from .analyzers import analyze_repo


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="aui-analyze")
    p.add_argument("repo", help="Path to an (already sandboxed) Angular repo")
    p.add_argument("--target", type=int, required=True, help="Target Angular major, e.g. 18")
    a = p.parse_args(argv)
    try:
        print(json.dumps(analyze_repo(a.repo, a.target), indent=2))
    except (FileNotFoundError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
