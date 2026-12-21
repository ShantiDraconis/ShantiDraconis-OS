"""Fonte única: a cópia do M-Core que o sistema lê, com proveniência (repositório, commit, blob).

Nada aqui altera o M-Core. O caminho vem de MCORE_PATH; se não existir e MCORE_AUTOCLONE=1,
faz um clone raso (só leitura) de MCORE_REPO no ref MCORE_REF.
"""
import hashlib
import os
import re
import subprocess

from .io import read_bytes

DEFAULT_REPO = "https://github.com/ShantiDraconis/M-Core"
GITHUB_WEB = "https://github.com/ShantiDraconis/M-Core"


def _git(root, *args):
    try:
        return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True,
                              timeout=60).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def git_blob_sha(path):
    """SHA-1 de blob do git (o mesmo que `git hash-object`), calculado sem depender do git."""
    data = read_bytes(path)
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class Source:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.kernel = os.path.join(self.root, "atk-kernel")
        if not os.path.isfile(os.path.join(self.kernel, "scripts", "terminal_gates.json")):
            raise FileNotFoundError(f"{self.root} não parece o M-Core (falta atk-kernel/scripts/terminal_gates.json)")
        self.commit = _git(self.root, "rev-parse", "HEAD") or None
        self.branch = _git(self.root, "rev-parse", "--abbrev-ref", "HEAD") or None
        self.remote = _git(self.root, "config", "--get", "remote.origin.url") or DEFAULT_REPO
        self.dirty = bool(_git(self.root, "status", "--porcelain", "--untracked-files=no"))

    def rel(self, path):
        return os.path.relpath(path, self.root)

    def provenance(self, relpath, line=None):
        """Registro de proveniência de um arquivo: caminho, commit, blob e link."""
        full = os.path.join(self.root, relpath)
        exists = os.path.isfile(full)
        rec = {"repo": self.remote, "commit": self.commit, "path": relpath, "exists": exists,
               "blob": git_blob_sha(full) if exists else None}
        if self.commit:
            rec["url"] = f"{GITHUB_WEB}/blob/{self.commit}/{relpath}" + (f"#L{line}" if line else "")
        if line:
            rec["line"] = line
        return rec

    def describe(self):
        return {"root": self.root, "repo": self.remote, "commit": self.commit, "branch": self.branch,
                "local_changes": self.dirty}


def locate(path=None):
    path = path or os.environ.get("MCORE_PATH") or os.path.join(os.getcwd(), "vendor", "m-core")
    if not os.path.isdir(path) and os.environ.get("MCORE_AUTOCLONE") == "1":
        repo = os.environ.get("MCORE_REPO", DEFAULT_REPO)
        ref = os.environ.get("MCORE_REF", "main")
        if not re.fullmatch(r"[A-Za-z0-9._/\-]+", ref):
            raise ValueError("MCORE_REF inválido")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        env = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1", GIT_TERMINAL_PROMPT="0")
        subprocess.run(["git", "clone", "--depth", "1", "--branch", ref, repo, path], check=True, env=env,
                       timeout=900)
    return Source(path)
