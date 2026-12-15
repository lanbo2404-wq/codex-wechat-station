import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import local_backend as backend

class BackendTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.paths=patch.multiple(backend,ROOT=self.root,DATA=self.root/'data',TOKEN=self.root/'token',CODEX=self.root/'codex.exe')
        self.paths.start();backend.prepare();backend.CODEX.touch()
        self.client=TestClient(backend.app)
        self.headers={'Authorization':'Bearer '+backend.TOKEN.read_text()}
    def tearDown(self):
        self.paths.stop();self.temp.cleanup()
    def test_authentication_and_session_path(self):
        self.assertEqual(self.client.post('/api/chat',json={'message':'hello'}).status_code,401)
        self.assertEqual(self.client.post('/api/chat',json={'message':'hello','threadId':'../private'},headers=self.headers).status_code,400)
    def test_attachment_outside_folder(self):
        self.assertEqual(self.client.post('/api/chat',json={'message':'hello','images':[str(self.root/'secret.png')]},headers=self.headers).status_code,400)
    def test_busy(self):
        backend.LOCK.acquire()
        try:self.assertIn('busy',''.join(backend.execute('hello','',[])))
        finally:backend.LOCK.release()
    def test_real_sse_contract_and_history(self):
        commands=[]
        def fake(command,**kwargs):
            commands.append(command)
            Path(command[command.index('--output-last-message')+1]).write_text('answer',encoding='utf-8')
            class Process:
                pid=123;returncode=0
                stdin=io.StringIO();stdout=io.StringIO('{"type":"item.completed","item":{"type":"agent_message"}}\n')
                def wait(self,timeout=None):return 0
                def poll(self):return 0
            return Process()
        with patch.object(backend.subprocess,'Popen',side_effect=fake):
            response=self.client.post('/api/chat',json={'message':'hello'},headers=self.headers)
        self.assertEqual(response.status_code,200)
        self.assertIn('data: [DONE]',response.text)
        data=[json.loads(l[6:]) for l in response.text.splitlines() if l.startswith('data: {')]
        answer=next(d for d in data if 'reply' in d)
        self.assertEqual(answer['reply'],'answer')
        self.assertTrue((backend.DATA/'sessions'/(answer['threadId']+'.json')).is_file())
        self.assertEqual(commands[0][commands[0].index('--sandbox')+1],'read-only')
    def test_missing_final_output_fails(self):
        class Process:
            pid=123;returncode=0
            stdin=io.StringIO();stdout=io.StringIO('')
            def wait(self,timeout=None):return 0
            def poll(self):return 0
        with patch.object(backend.subprocess,'Popen',return_value=Process()):
            result=''.join(backend.execute('hello','',[]))
        self.assertIn('no final answer',result)
        self.assertNotIn('[DONE]',result)

if __name__=='__main__':unittest.main()
