"""Leitura de arquivos que sempre fecha o descritor."""
import json


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def read_lines(path):
    return read_text(path).splitlines(keepends=True)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)
