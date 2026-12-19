"""nca_direct.py: the agent-free call to PMxAgent's /NCA (paper/SPEC.md "Follow-up arms", logs/deviations.md §32).
A local stub stands in for the R API. Run: python3 -m unittest discover -s harness/tests"""
import http.server, json, os, shutil, sys, tempfile, threading, time, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import nca_direct


class Stub(http.server.BaseHTTPRequestHandler):
    status, body, delay, seen = 200, b'{"n_drugs": [2]}', 0, []

    def do_POST(self):
        Stub.seen.append((self.path, self.headers["Content-Type"],
                          self.rfile.read(int(self.headers["Content-Length"])).decode()))
        time.sleep(Stub.delay)
        self.send_response(Stub.status); self.end_headers(); self.wfile.write(Stub.body)

    def log_message(self, *a):
        pass


class PostNca(unittest.TestCase):
    def setUp(self):
        Stub.status, Stub.body, Stub.delay, Stub.seen = 200, b'{"n_drugs": [2]}', 0, []
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}"

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close()

    def test_sends_the_shipped_call_and_records_the_answer(self):
        r = nca_direct.post_nca(self.url, "nca_benchmark.csv", 5)
        # PMxAgent's CLAUDE.md: curl -X POST http://localhost:5762/NCA -d 'data_file=nca_benchmark.csv'
        self.assertEqual(Stub.seen, [("/NCA", "application/x-www-form-urlencoded", "data_file=nca_benchmark.csv")])
        self.assertEqual((r.finished, r.http_status, r.body, r.error), (True, 200, b'{"n_drugs": [2]}', ""))
        self.assertGreaterEqual(r.seconds, 0)

    def test_http_error_is_an_answer_not_a_crash(self):
        Stub.status, Stub.body = 500, b'{"error": "boom"}'
        r = nca_direct.post_nca(self.url, "x.csv", 5)
        self.assertEqual((r.finished, r.http_status, r.body), (True, 500, b'{"error": "boom"}'))

    def test_no_answer_within_the_limit_is_recorded_as_not_finished(self):
        Stub.delay = 2
        r = nca_direct.post_nca(self.url, "x.csv", 0.5)
        self.assertEqual((r.finished, r.http_status, r.body), (False, None, b""))
        self.assertTrue(r.error)


class BrokenAnswer(unittest.TestCase):
    def test_connection_cut_mid_answer_is_recorded_not_raised(self):
        class Cut(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200); self.send_header("Content-Length", "1000"); self.end_headers()
                self.wfile.write(b"partial")   # then the server goes away

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Cut)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            r = nca_direct.post_nca(f"http://127.0.0.1:{srv.server_port}", "x.csv", 5)
        finally:
            srv.shutdown(); srv.server_close()
        self.assertEqual((r.finished, r.http_status), (False, None))
        self.assertIn("IncompleteRead", r.error)


class Check(unittest.TestCase):
    """One task's check: input in, call, input out, what PMxAgent wrote and the record kept; nothing left behind."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.pmx = os.path.join(self.d, "pmx")
        for sub in ("data", "figures"):
            os.makedirs(os.path.join(self.pmx, sub))
        open(os.path.join(self.pmx, "data", "old_run.csv"), "w").write("earlier")   # left by an earlier rep
        os.makedirs(os.path.join(self.d, "tasks", "T1_nca", "inputs"))
        open(os.path.join(self.d, "tasks", "T1_nca", "inputs", "nca_benchmark.csv"), "w").write("USUBJID\n1\n")
        self.patches = [mock.patch.object(nca_direct.run_arm, "PMX", self.pmx),
                        mock.patch.object(nca_direct.run_arm, "TASKS", os.path.join(self.d, "tasks")),
                        mock.patch.object(nca_direct.run_arm, "ARCHIVE", os.path.join(self.d, "archive")),
                        mock.patch.object(nca_direct, "OUT", os.path.join(self.d, "out"))]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.d)

    def run_check(self, post):
        with mock.patch.object(nca_direct, "post_nca", side_effect=post):
            return nca_direct.check("T1_nca")

    def test_input_is_there_for_the_call_and_gone_after_and_outputs_are_kept(self):
        def post(api, name, limit):
            self.assertEqual(os.listdir(os.path.join(self.pmx, "data")), ["nca_benchmark.csv"])   # earlier file moved out
            open(os.path.join(self.pmx, "data", "nca_out.csv"), "w").write("result")
            return nca_direct.Result(True, 200, 3.0, b"{}", "")
        res, out = self.run_check(post)
        self.assertTrue(res.finished)
        self.assertEqual([os.listdir(os.path.join(self.pmx, s)) for s in ("data", "figures")], [[], []])
        self.assertEqual(open(os.path.join(out, "pmxagent", "data", "nca_out.csv")).read(), "result")
        self.assertEqual(json.load(open(os.path.join(out, "meta.json")))["written_by_pmxagent"], ["data/nca_out.csv"])
        stray = os.path.join(self.d, "archive", "_nca_direct", "_stray")
        self.assertEqual(open(os.path.join(stray, os.listdir(stray)[0], "data", "old_run.csv")).read(), "earlier")

    def test_a_crash_during_the_call_still_removes_the_input_and_leaves_a_record(self):
        def post(api, name, limit):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.run_check(post)
        self.assertEqual(os.listdir(os.path.join(self.pmx, "data")), [])
        out = os.path.join(self.d, "out", "T1_nca")
        meta = json.load(open(os.path.join(out, os.listdir(out)[0], "meta.json")))
        self.assertEqual((meta["finished"], meta["error"]), (False, "interrupted: KeyboardInterrupt"))

    def test_unanswered_call_stops_the_remaining_tasks(self):
        calls = []
        def check(task):
            calls.append(task)
            return nca_direct.Result(False, None, 5400.0, b"", "TimeoutError"), "out"
        with mock.patch.object(nca_direct, "check", side_effect=check), \
                mock.patch.object(nca_direct.run_arm, "pmx_healthy", return_value=True), \
                mock.patch.object(sys, "argv", ["nca_direct.py", "T1_nca", "T3b_blq"]):
            with self.assertRaises(SystemExit) as cm:
                nca_direct.main()
        self.assertEqual(calls, ["T1_nca"])   # R may still be computing: a second call would queue behind it
        self.assertNotEqual(cm.exception.code, 0)


class Record(unittest.TestCase):
    def test_writes_meta_and_the_raw_answer(self):
        with tempfile.TemporaryDirectory() as d:
            res = nca_direct.Result(True, 200, 12.345, b'{"a": 1}', "")
            nca_direct.write_record(d, "T1_nca", "nca_benchmark.csv", "abc", res, ["data/out.csv"])
            meta = json.load(open(os.path.join(d, "meta.json")))
            self.assertEqual(open(os.path.join(d, "response.body"), "rb").read(), b'{"a": 1}')
        self.assertEqual(meta["request"], "POST /NCA data_file=nca_benchmark.csv")
        self.assertEqual((meta["task"], meta["finished"], meta["http_status"], meta["seconds"]),
                         ("T1_nca", True, 200, 12.3))
        self.assertEqual((meta["input_sha256"], meta["written_by_pmxagent"]), ("abc", ["data/out.csv"]))


if __name__ == "__main__":
    unittest.main()
