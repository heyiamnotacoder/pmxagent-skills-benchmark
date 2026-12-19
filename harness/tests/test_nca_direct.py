"""nca_direct.py: the agent-free call to PMxAgent's /NCA (paper/SPEC.md "Follow-up arms", logs/deviations.md §32).
A local stub stands in for the R API. Run: python3 -m unittest discover -s harness/tests"""
import http.server, json, os, sys, tempfile, threading, time, unittest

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
