"""Servidor HTTP (só biblioteca padrão): API JSON + interface web.

Uso:  MCORE_PATH=/caminho/do/M-Core python -m shanti_os.server
      variáveis: HOST (padrão 127.0.0.1), PORT (8000), SHANTI_DATA (./data), SHANTI_TOKEN (exige o cabeçalho
      X-Shanti-Token nas rotas que gravam no diário), SHANTI_LLM=claude (motor de conversa opcional).
"""
import json
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import source as source_mod
from .chat import Chat
from .io import read_bytes
from .system import ShantiOS

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


def build(mcore_path=None, data_dir=None):
    src = source_mod.locate(mcore_path)
    system = ShantiOS(src, data_dir or os.environ.get("SHANTI_DATA", os.path.join(os.getcwd(), "data")))
    return system, Chat(system)


def make_handler(system, chat, token=None):
    class H(BaseHTTPRequestHandler):
        server_version = "ShantiOS/0.1"

        def log_message(self, fmt, *args):
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 1_000_000:
                raise ValueError("corpo grande demais")
            return json.loads(self.rfile.read(n) or b"{}")

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path == "/api/estado":
                    return self._send(200, system.run("juiz", {"refresh": q.get("refresh") == "1"})["output"])
                if u.path == "/api/grafo":
                    return self._send(200, system.graph.export())
                if u.path == "/api/no":
                    return self._send(200, system.run("no", {"id": q.get("id", "")}, record=False)["output"])
                if u.path == "/api/rota":
                    return self._send(200, system.run("rota", {"target": q.get("alvo", "FINAL_ROOT")}, record=False)["output"])
                if u.path == "/api/eixos":
                    return self._send(200, system.run("eixos", record=False)["output"])
                if u.path == "/api/convergencia":
                    return self._send(200, system.run("convergencia", record=False)["output"])
                if u.path == "/api/programas":
                    return self._send(200, {"programs": {k: v[1] for k, v in system.programs.items()},
                                            "processes": system.proc[-50:], "engine": chat.engine.name,
                                            "engine_warning": getattr(chat.engine, "warning", None)})
                if u.path == "/api/diario":
                    return self._send(200, system.run("diario", {"n": int(q.get("n", 50))}, record=False)["output"])
                return self._static(u.path)
            except KeyError as e:
                return self._send(404, {"error": str(e)})
            except Exception as e:
                return self._send(500, {"error": f"{type(e).__name__}: {e}"})

        def do_POST(self):
            if token and self.headers.get("X-Shanti-Token") != token:
                return self._send(401, {"error": "token ausente ou errado"})
            u = urlparse(self.path)
            try:
                b = self._body()
                if u.path == "/api/conversa":
                    return self._send(200, chat.ask(str(b.get("text", "")), str(b.get("conversation", "default"))[:64]))
                if u.path == "/api/programas/rodar":
                    args = b.get("args") or {}
                    if not isinstance(args, dict):
                        raise ValueError("args deve ser objeto")
                    return self._send(200, system.run(str(b.get("program")), args))
                if u.path == "/api/propostas":
                    return self._send(200, system.propose(str(b.get("text", ""))[:8000]))
                return self._send(404, {"error": "rota desconhecida"})
            except KeyError as e:
                return self._send(404, {"error": str(e)})
            except Exception as e:
                return self._send(400, {"error": f"{type(e).__name__}: {e}"})

        def _static(self, path):
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            full = os.path.realpath(os.path.join(WEB, rel))
            if not full.startswith(os.path.realpath(WEB) + os.sep) or not os.path.isfile(full):
                return self._send(404, {"error": "não encontrado"})
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            return self._send(200, read_bytes(full), ctype)
    return H


def main():
    system, chat = build()
    host, port = os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "8000"))
    srv = ThreadingHTTPServer((host, port), make_handler(system, chat, os.environ.get("SHANTI_TOKEN")))
    print(f"Shanti OS em http://{host}:{port} · M-Core {system.src.commit} · motor de conversa: {chat.engine.name}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
