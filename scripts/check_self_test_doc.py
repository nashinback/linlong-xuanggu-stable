"""
Optional local check: if the diff between two SHAs touches app code under backend/ or frontend/,
report whether docs/SELF_TEST.md was updated in the same diff.

Not run in GitHub Actions (removed 2026-06); use manually before release if desired.

Usage (from repo root):
  python scripts/check_self_test_doc.py BASE_SHA HEAD_SHA
"""

from __future__ import annotations

import subprocess
import sys

SELF_TEST = "docs/SELF_TEST.md"


def _changed_paths(base: str, head: str) -> list[str]:
    r = subprocess.run(
        ["git", "diff", "--name-only", "--diff-filter=ACMRT", base, head],
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0:
        print(
            f"check_self_test_doc: git diff {base} {head} failed:\n{r.stderr}",
            file=sys.stderr,
        )
        sys.exit(r.returncode or 1)
    return [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]


def _is_critical_app_path(path: str) -> bool:
    if path.startswith("backend/tests/"):
        return False
    if path.startswith("backend/"):
        return True
    if path.startswith("frontend/node_modules/") or path.startswith("frontend/dist/"):
        return False
    if path.startswith("frontend/"):
        return True
    return False


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: check_self_test_doc.py BASE_SHA HEAD_SHA", file=sys.stderr)
        return 2
    base, head = sys.argv[1], sys.argv[2]
    paths = _changed_paths(base, head)
    if not paths:
        return 0

    critical = [p for p in paths if _is_critical_app_path(p)]
    if not critical:
        return 0

    if SELF_TEST in paths:
        return 0

    print(
        "提示：本次变更包含 backend/ 或 frontend/ 下的应用代码，但未修改 "
        f"`{SELF_TEST}`。\n"
        "（CI 已不再强制；建议在发版或大功能合并前补自测文档。）\n"
        "触发检查的文件示例（最多 8 条）：",
        file=sys.stderr,
    )
    for p in critical[:8]:
        print(f"  - {p}", file=sys.stderr)
    if len(critical) > 8:
        print(f"  ... 另有 {len(critical) - 8} 个文件", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
