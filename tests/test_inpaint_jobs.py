"""Timeout retry and cancellation must release resources and preserve basic results."""
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from photo3d import server

class InpaintJobs(unittest.TestCase):
    def run_job(self, modes, cancelled=False, mode='standard'):
        processes = []
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def launch(args, **kwargs):
                mode = modes[len(processes)]
                destination = Path(args[args.index('--outdir')+1])
                class Process:
                    returncode = 0 if mode == 'done' else None
                    terminated = False
                    def poll(self): return self.returncode
                    def terminate(self): self.terminated = True; self.returncode = -15
                    def wait(self, **kwargs): return self.returncode
                    def kill(self): self.terminate()
                process = Process(); processes.append(process)
                if mode == 'done':
                    (destination / 'protected.ply').write_text('test')
                    (destination / 'report.json').write_text(json.dumps({'total_seconds':1, 'image_size':[224,224]}))
                return process
            server.BUSY = True; server.CANCEL['job'] = cancelled
            def fallback(command, **kwargs):
                folder = Path(command[-1]); folder.mkdir(parents=True)
                (folder / 'fallback.json').write_text(json.dumps({'image_size':[224,224]}))
                return SimpleNamespace(returncode=0)
            with patch.object(server, 'ROOT', root), patch.object(server.subprocess, 'Popen', side_effect=launch), patch.object(server.subprocess, 'run', side_effect=fallback), patch.object(server, 'INPAINT_ATTEMPTS', ((320,70,140,0),(224,40,80,0))):
                server.inpaint_worker('job','source',mode)
            result = server.JOBS.pop('job')
            self.assertFalse(server.BUSY)
            self.assertNotIn('job', server.CANCEL)
            return result, processes

    def test_timeout_terminates_then_retries_with_smaller_input(self):
        result, processes = self.run_job(['timeout','done'])
        self.assertEqual(result['state'], 'done')
        self.assertTrue(result['retried'])
        self.assertTrue(result['mesh'].endswith('protected.ply'))
        self.assertTrue(processes[0].terminated)

    def test_both_timeouts_use_explicit_simple_background(self):
        result, processes = self.run_job(['timeout','timeout'])
        self.assertEqual(result['state'], 'done')
        self.assertEqual(result['fallback'], 'simple_background')
        self.assertTrue(all(p.terminated for p in processes))

    def test_cancel_never_starts_retry(self):
        result, processes = self.run_job(['timeout'], cancelled=True)
        self.assertEqual(result['state'], 'error')
        self.assertIn('중단', result['error'])
        self.assertEqual(len(processes), 1)

    def test_requested_fast_mode_is_not_reported_as_timeout_retry(self):
        result, _ = self.run_job(['done'], mode='fast')
        self.assertEqual(result['state'], 'done')
        self.assertFalse(result['retried'])

if __name__ == '__main__': unittest.main()
