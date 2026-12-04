'''
Interface layer to allow HTTP messages between client and server from 
a webpage in ../frontend/
'''
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import network

try:
    from dotenv import load_dotenv
    load_dotenv() # local runs read SERVER_HOST from the .env in the repo root
except ImportError:
    pass # the client VM has no python-dotenv, it gets SERVER_HOST from install-client.ps1

SERVER_HOST = os.environ.get('SERVER_HOST')
if not SERVER_HOST:
    print('SERVER_HOST environment variable is not set')
    sys.exit(1)

WEB_BIND = '0.0.0.0'
WEB_PORT = int(os.environ.get('WEB_PORT', 80)) # 80 on the VM; ports below 1024 need root on Linux/macOS, so local runs can set WEB_PORT=8080 in .env
MAX_BODY = 4096
INDEX = Path(__file__).resolve().parent.parent / 'frontend' / 'index.html'


class handler(BaseHTTPRequestHandler):
    

    def _send(self, status: int, body: str, content_type: str) -> None:
        '''
        Writes a full HTTP response: status line, headers, blank line, body.

        Args:

            status       (int)    : HTTP status code, e.g. 200, 400, 502
            body         (string) : response body, encoded as utf-8 before sending
            content_type (string) : Content-Type header value, e.g. 'application/json'

        Returns:

            None : the response is written to the client connection
        '''
        data = body.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status: int, payload: dict) -> None:
        '''
        Writes a JSON response

        Args:

            status  (int)  : HTTP status code
            payload (dict) : data serialized to the JSON response body

        Returns:

            None : the response is written to the client connection
        '''
        self._send(status, json.dumps(payload), 'application/json')

    def do_GET(self) -> None:
        '''
        Serves the frontend page at '/'
        '''
        if self.path != '/':
            self._send(404, 'not found', 'text/plain')
            return
        try:
            page = INDEX.read_text(encoding='utf-8')
        except OSError as e:
            print(f'could not read {INDEX}: {e}')
            self._send(500, 'frontend page missing', 'text/plain')
            return
        self._send(200, page, 'text/html; charset=utf-8')

    def do_POST(self) -> None:
        '''
        Accepts {"message": "..."} at '/send'. If the message is one of the supported queries
        it is forwarded to the server over TCP, otherwise it is rejected without contacting the server.
        Returns {"response": "..."}
        '''
        if self.path != '/send':
            self._send(404, 'not found', 'text/plain')
            return

        try:
            length = int(self.headers.get('Content-Length', 0))
        except ValueError:
            self._json(400, {'error': 'invalid Content-Length'})
            return
        if length > MAX_BODY:
            self._json(413, {'error': 'message too large'})
            return

        try:
            message = json.loads(self.rfile.read(length))['message']
        except (ValueError, KeyError, TypeError):
            self._json(400, {'error': 'expected JSON like {"message": "hi"}'})
            return

        if not isinstance(message, str):
            self._json(400, {'error': 'message must be text'})
            return

        # only the three supported queries go to the server, it is sent the query id (Q1, Q2 or Q3)
        query_id = None
        for qid in network.QUERIES:
            if message.strip().lower() == network.QUERIES[qid].lower(): # ignores case and outer spaces
                query_id = qid
        if query_id is None: # anything else is rejected here, the server is never contacted
            self._json(200, {'response': network.REJECT})
            return

        try:
            reply = network.nodes(SERVER_HOST, network.PORT).send_msg(query_id)
        except OSError as e:
            print(f'upstream failure talking to {SERVER_HOST}:{network.PORT}: {e}')
            self._json(502, {'error': f'could not reach server: {e}'})
            return

        self._json(200, {'response': reply})


if __name__ == '__main__':
    print(f'Web app on {WEB_BIND}:{WEB_PORT}, forwarding to {SERVER_HOST}:{network.PORT}')
    ThreadingHTTPServer((WEB_BIND, WEB_PORT), handler).serve_forever()
