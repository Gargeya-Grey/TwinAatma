import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest import mock
from support import TempVaultCase, ROOT

class LockRepairTests(TempVaultCase):
    def setUp(self):
        super().setUp()
        self.holders=[]

    def tearDown(self):
        for proc in self.holders:
            self.stop(proc)
        super().tearDown()

    def holder(self, kind):
        code='''import sys\nfrom pathlib import Path\nfrom knowledgeos import gate,indexer\nvault=Path(sys.argv[1])\nlock=gate._lock(vault) if sys.argv[2]=='gate' else indexer._rebuild_lock(vault)\nwith lock:\n print('READY',flush=True)\n sys.stdin.read()\n'''
        proc=subprocess.Popen([sys.executable,'-B','-c',code,str(self.vault),kind],cwd=ROOT,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=os.environ.copy())
        self.holders.append(proc)
        self.assertEqual(proc.stdout.readline().strip(),'READY')
        return proc

    @staticmethod
    def stop(proc):
        if proc.poll() is None:
            proc.communicate('',timeout=15)

    def test_a_live_index_writer_keeps_ownership(self):
        from knowledgeos import indexer
        self.holder('index')
        with mock.patch.object(indexer,'LOCK_WAIT_SECONDS',0.2):
            with self.assertRaises(indexer.IndexBusyError):
                indexer.rebuild_index(self.vault)

    def test_a_live_gate_writer_keeps_ownership(self):
        from knowledgeos import gate
        self.holder('gate')
        with mock.patch.object(gate,'LOCK_WAIT_SECONDS',0.2):
            result=self.api().propose_self_update('Test','heuristics','* A test rule.',mode='append')
        self.assertIn('error',result)
        self.assertTrue(result.get('retryable'))

    def test_killed_index_owner_recovers_without_waiting_for_age(self):
        from knowledgeos import indexer
        proc=self.holder('index')
        proc.kill();proc.communicate(timeout=15)
        with mock.patch.object(indexer,'LOCK_WAIT_SECONDS',0.2):
            self.assertIsInstance(indexer.rebuild_index(self.vault),dict)

    def test_a_file_that_an_older_version_left_behind_does_not_refuse_a_writer(self):
        """0.5.1 wrote its owner into the lock file. A stopped process left it there, whole or cut short."""
        from knowledgeos.locking import file_lock
        target=self.vault/'.knowledgeos/old.lock'
        target.parent.mkdir(exist_ok=True)
        for left in (b'', b'{"pid"', b'{"pid": %d, "token": "x"}' % os.getpid()):
            with self.subTest(left=left):
                target.write_bytes(left)
                began=time.monotonic()
                with file_lock(target,timeout=5):
                    self.assertFalse(target.exists())
                self.assertLess(time.monotonic()-began,2)

    def test_a_process_stopped_at_any_file_operation_leaves_no_lock(self):
        from knowledgeos.locking import file_lock
        target=self.vault/'.knowledgeos/stopped.lock'
        code='''import os,sys\nfrom pathlib import Path\nfrom knowledgeos.locking import file_lock\nat,n=int(sys.argv[2]),0\ndef wrap(name):\n real=getattr(os,name)\n def call(*a,**k):\n  global n\n  n+=1\n  if n==at: os._exit(77)\n  return real(*a,**k)\n return call\nfor name in ('open','write','unlink','close','fsync'): setattr(os,name,wrap(name))\nwith file_lock(Path(sys.argv[1]),timeout=5): pass\nos._exit(0)\n'''
        stops=0
        for at in range(1,20):
            target.parent.mkdir(exist_ok=True)
            target.write_text('left by an older version',encoding='utf-8')
            done=subprocess.run([sys.executable,'-B','-c',code,str(target),str(at)],cwd=ROOT,stdin=subprocess.DEVNULL,timeout=60)
            began=time.monotonic()
            with file_lock(target,timeout=5): pass
            self.assertLess(time.monotonic()-began,2,f'stopped at {at}')
            if done.returncode==0: break
            self.assertEqual(done.returncode,77)
            stops+=1
        self.assertGreaterEqual(stops,3)

    def test_a_link_in_the_place_of_a_lock_is_refused(self):
        from knowledgeos.locking import file_lock
        outside=self.vault/'note.md'
        outside.write_text('mine',encoding='utf-8')
        target=self.vault/'.knowledgeos/linked.lock'
        target.parent.mkdir(exist_ok=True)
        os.link(outside,target)
        with self.assertRaises(OSError):
            with file_lock(target,timeout=0.1): pass
        self.assertEqual(outside.read_text(encoding='utf-8'),'mine')

if __name__=='__main__': unittest.main()
