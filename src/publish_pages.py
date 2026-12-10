# -*- coding: utf-8 -*-
"""docs/ 를 gh-pages 브랜치로 발행한다 (GitHub Actions 안에서만 동작).

GitHub Pages가 `gh-pages` 브랜치를 바라보고 있어서, 리포트를 만든 뒤 이 브랜치를
같이 갱신해야 사이트가 최신 상태로 유지된다. 작업 트리는 건드리지 않고 git 객체만
만들어 커밋을 밀어 넣는다(체크아웃 상태에서 안전).

로컬 실행에서는 아무 것도 하지 않는다(GITHUB_ACTIONS=true 일 때만).
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
BRANCH = "gh-pages"


IDENT = {
    "GIT_AUTHOR_NAME": "github-actions[bot]",
    "GIT_AUTHOR_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com",
    "GIT_COMMITTER_NAME": "github-actions[bot]",
    "GIT_COMMITTER_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com",
}


def _run(args, **kw):
    env = dict(os.environ)
    env.update(IDENT)
    kw.setdefault("env", env)
    return subprocess.run(args, capture_output=True, text=True, cwd=ROOT, **kw)


def publish(docs=DOCS, branch=BRANCH):
    files = sorted(f for f in os.listdir(docs) if os.path.isfile(os.path.join(docs, f)))
    if not files:
        print("발행할 파일 없음 — 건너뜀")
        return False
    entries = []
    for name in files:
        h = _run(["git", "hash-object", "-w", os.path.join(docs, name)])
        if h.returncode != 0:
            print(f"해시 실패 {name}: {h.stderr.strip()}")
            return False
        entries.append(f"100644 blob {h.stdout.strip()}\t{name}")
    tree = _run(["git", "mktree"], input="\n".join(entries) + "\n")
    if tree.returncode != 0:
        print(f"mktree 실패: {tree.stderr.strip()}")
        return False
    _run(["git", "fetch", "--depth=1", "origin", branch])
    parent = _run(["git", "rev-parse", "FETCH_HEAD"])
    msg = f"docs: report {files[0] if files else ''}".strip()
    commit_cmd = ["git", "commit-tree", tree.stdout.strip(), "-m", msg]
    if parent.returncode == 0 and parent.stdout.strip():
        commit_cmd += ["-p", parent.stdout.strip()]
    commit = _run(commit_cmd)
    if commit.returncode != 0:
        print(f"commit-tree 실패: {commit.stderr.strip()}")
        return False
    push = _run(["git", "push", "origin", f"{commit.stdout.strip()}:refs/heads/{branch}"])
    if push.returncode != 0:
        print(f"::warning::gh-pages 푸시 실패: {push.stderr.strip()}")
        return False
    print(f"gh-pages 발행 완료 ({len(files)}개 파일)")
    return True


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true" and "--force" not in sys.argv:
        print("로컬 실행 — gh-pages 발행 생략")
        return 0
    return 0 if publish() else 1


if __name__ == "__main__":
    raise SystemExit(main())
