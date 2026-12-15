import io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import app

class BridgeTests(unittest.TestCase):
    def test_existing_backend_without_model_key(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with patch.multiple(app,DB_PATH=root/'db.sqlite',ATTACH_DIR=root/'attachments',TOKEN_PATH=root/'absent'),patch.object(app,'load_config',return_value={'backendUrl':'http://127.0.0.1:9876/api/chat'}):
                app.init_db()
                calls=[]
                def reply(req,timeout):
                    calls.append(req)
                    return io.BytesIO(b'data: {"reply":"hello","threadId":"test"}\n\n')
                with patch.object(app.urllib.request,'urlopen',side_effect=reply),patch.dict(app.os.environ,{},clear=True):
                    self.assertEqual(app.codex_server_reply('scope','person','question',['photo.png']),'hello')
                self.assertEqual(calls[0].full_url,'http://127.0.0.1:9876/api/chat')
                self.assertNotIn('Authorization',calls[0].headers)
                self.assertEqual(json.loads(calls[0].data)['images'],['photo.png'])
    def test_bridge_no_longer_calls_model_provider(self):
        source=Path(app.__file__).read_text(encoding='utf-8-sig')
        self.assertNotIn('api.deepseek.com',source)
        self.assertNotIn('def analyze_image',source)
        self.assertNotIn('VISION_CONFIG_CANDIDATES',source)
    def test_new_install_reuses_backend(self):
        cfg=json.loads(Path(__file__).with_name('config.example.json').read_text(encoding='utf-8-sig'))
        self.assertEqual(cfg['backendMode'],'external')

if __name__=='__main__':unittest.main()
