import json
import os
import sys
import tempfile
import threading
import types
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fixture  # noqa: E402
from shanti_os.chat import Chat, ClaudeEngine, DeterministicEngine  # noqa: E402
from shanti_os.journal import Journal  # noqa: E402
from shanti_os.server import make_handler  # noqa: E402
from shanti_os.source import Source  # noqa: E402
from shanti_os.system import ShantiOS  # noqa: E402
from shanti_os.states import STATES  # noqa: E402


def make(verdict=None, external_rh=False):
    tmp = tempfile.mkdtemp()
    root = fixture.build(os.path.join(tmp, "m-core"), verdict, external_rh)
    return ShantiOS(Source(root), os.path.join(tmp, "data"))


class JournalTest(unittest.TestCase):
    def test_chain_and_tamper(self):
        path = os.path.join(tempfile.mkdtemp(), "j.jsonl")
        j = Journal(path)
        for i in range(3):
            j.append("x", {"i": i})
        self.assertTrue(j.verify()["ok"])
        lines = open(path).read().splitlines()
        e = json.loads(lines[1]); e["payload"]["i"] = 99; lines[1] = json.dumps(e)
        open(path, "w").write("\n".join(lines) + "\n")
        self.assertEqual(j.verify(), {"ok": False, "broken_at": 2})


class GraphTest(unittest.TestCase):
    def test_graph_and_provenance(self):
        s = make()
        g = s.graph
        self.assertIn("ATK.Teste.ponte_ok", g.decls)
        self.assertNotIn("falso", " ".join(g.decls))  # declaração dentro de comentário não entra
        n = g.node("decl:ATK.Teste.ponte_ok")
        self.assertTrue(n["found"])
        self.assertEqual(n["provenance"]["path"], "atk-kernel/ATK/Teste.lean")
        self.assertEqual(len(n["provenance"]["blob"]), 40)
        self.assertEqual(n["saved_audit"]["axioms"], ["propext"])
        self.assertIn("linha:RH", g.closure("B1", "up"))
        self.assertIn("decl:ATK.Teste.ponte_ok", g.closure("FINAL_ROOT", "down"))
        self.assertEqual(g.resolve("riemann"), "linha:RH")
        self.assertEqual(g.resolve("o6"), "O6")


class JudgeTest(unittest.TestCase):
    def test_registry_never_closes_a_line(self):
        # O1m e B1 estão registrados como fechados, mas o juiz não aceitou: a linha fica ABERTA.
        s = make({"RH": False})
        rh = next(l for l in s.run("juiz")["output"]["lines"] if l["id"] == "RH")
        self.assertEqual(rh["state"], "ABERTA")

    def test_only_judge_closes(self):
        s = make({"RH": True})
        out = s.run("juiz")["output"]
        states = {l["id"]: l["state"] for l in out["lines"]}
        self.assertEqual(states, {"RH": "FECHADA", "BSD": "ABERTA"})
        self.assertFalse(out["certificate_issued_here"])

    def test_route(self):
        s = make()
        r = s.run("rota", {"target": "BSD"})["output"]
        self.assertEqual(r["pending"], ["O6"])
        r = s.run("rota", {"target": "RH"})["output"]
        self.assertIn("sorry", r["gate_template"]["text"])
        self.assertIsNotNone(r["warning"])  # produtor equivalente ao enunciado
        self.assertEqual(s.run("rota", {"target": "nada"})["process"]["status"], "erro")


class StatesTest(unittest.TestCase):
    def test_obligation_states(self):
        g = make().graph
        self.assertEqual(g.nodes["B1"]["state"], "VERIFIED")  # registro fechado + auditoria padrão salva
        self.assertEqual(g.nodes["O1m"]["state"], "VERIFICATION_REQUIRED")  # registro fechado sem teorema de prova
        self.assertEqual(g.nodes["O6"]["state"], "OPEN_MATH")

    def test_line_and_root_states(self):
        out = make({"RH": True}).run("juiz")["output"]
        self.assertEqual({l["id"]: l["final_state"] for l in out["lines"]}, {"RH": "CLOSED_MATH", "BSD": "PROOF_REQUIRED"})
        fr = out["summary"]["FINAL_ROOT"]
        self.assertEqual(fr["state"], "WITNESS_REQUIRED")
        self.assertEqual(fr["missing_lines"], ["BSD"])
        out = make({}).run("juiz")["output"]
        self.assertEqual({l["id"]: l["final_state"] for l in out["lines"]}, {"RH": "VERIFICATION_REQUIRED", "BSD": "PROOF_REQUIRED"})

    def test_external_proof_does_not_close(self):
        # Mesmo com o juiz aceitando e certificado salvo, prova externa não fecha (regra de 21/12).
        for verdict in ({"RH": True}, {}):
            out = make(verdict, external_rh=True).run("juiz")["output"]
            rh = next(l for l in out["lines"] if l["id"] == "RH")
            self.assertEqual(rh["final_state"], "PROOF_REQUIRED")
            self.assertIn("lsernau/grh-lean@72fead102f", rh["final_state_reason"])
            self.assertEqual(rh["external_proof"]["imports"], ["import Main"])

    def test_no_null_anywhere(self):
        s = make()
        out = s.run("juiz")["output"]
        self.assertIsInstance(out["summary"]["FINAL_ROOT"], dict)
        for l in out["lines"]:
            self.assertIn(l["final_state"], STATES)
            for p in l["bridges"] + l["obligations"]:
                self.assertIn(p["state"], STATES)
        for n in s.graph.nodes.values():
            if n["type"] == "obrigacao":
                self.assertIn(n["state"], STATES)
        c = Chat(s, DeterministicEngine(s))
        for q in ("estado", "rota FINAL_ROOT", "rota RH", "O6", "estados"):
            txt = c.ask(q)["text"]
            self.assertNotIn("= null", txt)
            self.assertNotRegex(txt, r"\bNone\b|\bnull\b")


class ChatTest(unittest.TestCase):
    def test_deterministic(self):
        s = make()
        c = Chat(s, DeterministicEngine(s))
        self.assertIn("FINAL_ROOT", c.ask("estado")["text"])
        self.assertIn("O6", c.ask("o que falta para BSD?")["text"])
        self.assertIn("ATK.Teste.ponte_ok", c.ask("B1")["text"])
        p = c.ask("proponho: atacar O6 pela via de Heegner")
        self.assertIn("HIPÓTESE", p["text"])
        self.assertEqual(p["data"]["targets"], ["O6"])
        self.assertTrue(s.journal.verify()["ok"])

    def test_claude_engine_tool_loop(self):
        s = make()
        calls = []

        def blk(**kw):
            return types.SimpleNamespace(**kw)

        responses = [
            blk(stop_reason="tool_use", content=[blk(type="tool_use", id="t1", name="rodar_programa",
                                                     input={"programa": "rota", "argumentos": {"target": "BSD"}})]),
            blk(stop_reason="end_turn", content=[blk(type="text", text="Falta O6.")]),
        ]

        class Msgs:
            def create(self, **kw):
                calls.append(kw)
                return responses[len(calls) - 1]

        client = types.SimpleNamespace(beta=types.SimpleNamespace(messages=Msgs()))
        eng = ClaudeEngine(s, client=client)
        out = eng.answer("o que falta em BSD, em detalhe")
        self.assertEqual(out["text"], "Falta O6.")
        self.assertEqual(calls[0]["model"], "claude-opus-5-5")
        self.assertEqual(calls[0]["fallbacks"], "default")
        tool_result = calls[1]["messages"][2]["content"][0]
        self.assertEqual(tool_result["tool_use_id"], "t1")
        self.assertIn('"pending": ["O6"]', tool_result["content"])

    def test_claude_refusal(self):
        s = make()
        r = types.SimpleNamespace(stop_reason="refusal", content=[])
        client = types.SimpleNamespace(beta=types.SimpleNamespace(
            messages=types.SimpleNamespace(create=lambda **kw: r)))
        self.assertIn("recusou", ClaudeEngine(s, client=client).answer("x")["text"])


class ServerTest(unittest.TestCase):
    def test_http(self):
        s = make({"RH": True})
        srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(s, Chat(s, DeterministicEngine(s)), token="seg"))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            est = json.load(urllib.request.urlopen(base + "/api/estado"))
            self.assertEqual(est["summary"]["LINES_GREEN"], "1/2")
            self.assertIn(b"Shanti OS", urllib.request.urlopen(base + "/").read())
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(base + "/../tests/fixture.py")
            self.assertEqual(e.exception.code, 404)
            req = urllib.request.Request(base + "/api/conversa", data=b'{"text":"estado"}',
                                         headers={"Content-Type": "application/json"})
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(req)
            self.assertEqual(e.exception.code, 401)
            req.add_header("X-Shanti-Token", "seg")
            self.assertIn("FINAL_ROOT", json.load(urllib.request.urlopen(req))["text"])
        finally:
            srv.shutdown()
            srv.server_close()


@unittest.skipUnless(os.environ.get("MCORE_PATH"), "defina MCORE_PATH com uma cópia do M-Core")
class RealMCoreTest(unittest.TestCase):
    def test_real(self):
        s = ShantiOS(Source(os.environ["MCORE_PATH"]), tempfile.mkdtemp())
        out = s.run("juiz")["output"]
        self.assertEqual(len(out["lines"]), 7)
        for l in out["lines"]:  # nada fecha sem a saída de compilação do kernel
            if not out["kernel_environment"]["file_status"]:
                self.assertNotEqual(l["state"], "FECHADA")
        self.assertTrue(s.run("convergencia")["output"]["available"])
        self.assertEqual(s.graph.stats()["declarations_not_found"], [])
        self.assertIn(out["summary"]["FINAL_ROOT"]["state"], STATES)
        for n in s.graph.nodes.values():
            if n["type"] == "obrigacao":
                self.assertIn(n["state"], STATES)


if __name__ == "__main__":
    unittest.main()
