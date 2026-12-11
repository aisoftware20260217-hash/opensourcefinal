import http.client
import json
from pathlib import Path
import sys
import threading
import tempfile
from unittest.mock import patch
import unittest
from http.server import ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from photo3d.server import Handler


class LocalServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse(); status = response.status; data = response.read(); conn.close()
        return status, data

    def test_health_and_local_assets(self):
        status, data = self.request('GET', '/api/health')
        self.assertEqual(status, 200); self.assertEqual(json.loads(data)['device'], 'cpu')
        self.assertEqual(self.request('GET', '/vendor/three.module.js')[0], 200)
        self.assertEqual(self.request('GET', '/index.html')[0], 200)

    def test_external_origin_and_host_rejected(self):
        self.assertEqual(self.request('GET', '/api/health', headers={'Host': 'other.example'})[0], 403)
        self.assertEqual(self.request('POST', '/api/depth', b'photo', {'Origin': 'https://other.example'})[0], 403)

    def test_invalid_upload_and_path_rejected(self):
        self.assertEqual(self.request('POST', '/api/depth?size=999', b'photo')[0], 400)
        self.assertEqual(self.request('POST', '/api/inpaint', b'{"source":"../README.md"}')[0], 400)
        self.assertEqual(self.request('POST', '/api/inpaint', b'{"source":"demo","mode":"unknown"}')[0], 400)
        self.assertEqual(self.request('POST', '/api/cancel/missing', b'')[0], 404)
        self.assertEqual(self.request('GET', '/../README.md')[0], 404)
        self.assertEqual(self.request('GET', '/outputs/../../README.md')[0], 404)

    def test_video_export_rejects_non_video(self):
        self.assertEqual(self.request('POST', '/api/comparison-video', b'not-video', {'Content-Type': 'video/webm'})[0], 400)
        self.assertEqual(self.request('POST', '/api/comparison-video', b'not-video', {'Content-Type': 'text/plain'})[0], 400)

    def test_examples_keep_failed_cases_and_rewrite_baseline(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / 'dist/demo/demo.json'
            catalog.parent.mkdir(parents=True)
            catalog.write_text(json.dumps([
                {'base': './samples/0/', 'precomputed': None, 'failure': 'time limit'},
                {'base': './samples/1/', 'precomputed': {'mesh': './samples/1/result.ply', 'plate': './samples/1/repair-plate.png', 'baseline': './samples/1/single-layer.ply'}},
            ]))
            report_page = root / 'dist/demo/quality/index.html'
            report_page.parent.mkdir()
            report_page.write_text('<h1>Quality report</h1>')
            with patch('photo3d.server.ROOT', root):
                status, data = self.request('GET', '/api/examples')
                self.assertEqual(self.request('GET', '/demo/quality/')[0], 200)
            self.assertEqual(status, 200)
            examples = json.loads(data)
            self.assertIsNone(examples[0]['precomputed'])
            self.assertEqual(examples[1]['precomputed']['baseline'], '/demo/samples/1/single-layer.ply')


if __name__ == '__main__':
    unittest.main()
