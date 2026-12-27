"""Check all blobs reachable from the pushed commits without displaying matches."""
from pathlib import Path
import re
import subprocess
import sys


LOCAL = re.compile(
    r"(^|/)(?:\.env(?!\.example$)(?:\..*)?|[^/]*\.local\.json|obsidian_export\.json|"
    r"(?:gmail_)?(?:credentials|token)\.json|.*\.(?:db|sqlite3?|pem|key|pdf))$"
    r"|^(?:data|inbox_audio|logs|work|output|models|\.venv)/", re.I
)
SENSITIVE = re.compile(
    rb"(?:gh[pousr]_|github_pat_|sk-|secret_|ya29\.|GOCSPX-|AIza|AKIA|ntn_)[\w-]{16,}"
    rb"|-----BEGIN [A-Z ]*PRIVATE KEY-----|[a-z]:[\\/]+Users[\\/]+[^\\/\s]+"
    rb"|(?:notion\.so/|collection://)[\da-f-]{32,}"
    rb"|(?:NOTION_\w+_ID|NOTION_API_TOKEN|OPENAI_API_KEY)[ \t]*=[ \t]*[\x22\x27]?[\w-]{16,}", re.I
)


def git(*args):
    return subprocess.check_output(["git", *args])


def check(heads):
    if not heads:
        return
    commits = git("rev-list", *heads).splitlines()
    objects = set()
    for commit in commits:
        sha = commit.decode()
        if any(not email.lower().endswith(b"@users.noreply.github.com")
               for email in git("show", "-s", "--format=%ae%n%ce", sha).splitlines()):
            sys.exit(f"Personal commit address detected in {sha[:10]}.")
        for row in git("ls-tree", "-rz", sha).split(b"\0"):
            if not row:
                continue
            meta, name = row.split(b"\t", 1)
            if LOCAL.search(name.decode(errors="replace")):
                sys.exit(f"Local-only file detected in {sha[:10]}.")
            objects.add(meta.split()[-1])
    with subprocess.Popen(["git", "cat-file", "--batch"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as proc:
        for oid in objects:
            proc.stdin.write(oid + b"\n")
            proc.stdin.flush()
            size = int(proc.stdout.readline().split()[-1])
            data = proc.stdout.read(size)
            assert proc.stdout.read(1) == b"\n"
            if SENSITIVE.search(data):
                proc.stdin.close()
                sys.exit(f"Possible private data in object {oid.decode()[:10]}. Review locally.")
        proc.stdin.close()
    if proc.returncode:
        sys.exit("Git object check failed.")
    print(f"Privacy checks passed for {len(commits)} commits and {len(objects)} blobs.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--pre-push"]:
        check([sha for _, sha, _, _ in map(str.split, sys.stdin) if sha.strip("0")])
    else:
        check(sys.argv[1:] or ["HEAD"])
