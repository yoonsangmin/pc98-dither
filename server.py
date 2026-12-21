from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import os,sys,subprocess,json,webbrowser,threading,shutil
from urllib.parse import urlsplit
os.chdir(Path(__file__).resolve().parent)
if not shutil.which('node'):sys.exit('Node.js required. See README.md')
lock=threading.Lock()
files={'/':'results/fade-picks/cloth.html','/upload.js':'results/fade-picks/upload.js','/regions/ink.js':'results/regions/ink.js','/regions/budget/extra.js':'results/regions/budget/extra.js'}
for n in ('studio.html','editor.js','celpng.js','brush.js'):
 files['/cel/'+n]='results/cel-lab/'+n
class Handler(BaseHTTPRequestHandler):
 def respond(self,code,body,kind='application/json'):
  self.send_response(code)
  self.send_header('Content-Type',kind+'; charset=utf-8')
  self.send_header('Cache-Control','no-store')
  self.send_header('X-Frame-Options','DENY')
  self.send_header('Content-Length',str(len(body)))
  self.end_headers()
  self.wfile.write(body)
 def do_GET(self):
  f=files.get(urlsplit(self.path).path)
  if self.headers.get('Host')!=host or not f:return self.respond(404,b'{}')
  self.respond(200,Path(f).read_bytes(),'text/html' if f.endswith('html') else 'text/javascript')
 def do_POST(self):
  if self.path not in ('/regions/upload','/cel/render') or self.headers.get('Host')!=host or self.headers.get('Origin')!='http://'+host or self.headers.get_content_type()!='application/json':return self.respond(403,b'{}')
  try:
   size=int(self.headers.get('Content-Length','0'))
   if not 0<size<=32000000:return self.respond(413,b'{"error":"Image too large"}')
   data=self.rfile.read(size)
   with lock:
    result=subprocess.run([sys.executable,'-B','-X','utf8','scripts/cel_lab_job.py' if self.path=='/cel/render' else 'scripts/upload_job.py'],input=data,stdout=subprocess.PIPE,timeout=600,check=True)
   json.loads(result.stdout)
   self.respond(200,result.stdout)
  except Exception as e:
   print(e)
   self.respond(500,b'{"error":"Processing failed. See terminal."}')
server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
host='127.0.0.1:'+str(server.server_port)
print('http://'+host+'/',flush=True)
if '--no-browser' not in sys.argv:webbrowser.open('http://'+host+'/')
try:server.serve_forever()
except KeyboardInterrupt:pass
finally:server.server_close()
