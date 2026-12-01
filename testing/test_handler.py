'''
Checks that web.py's HTTP handler forwards the supported queries to the server and rejects anything else.
'''
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'backend'))

with mock.patch.dict('os.environ', {'SERVER_HOST': '10.9.8.7'}):
    import web

def request(message: str) -> bytes:
    '''builds a raw POST /send request carrying message'''
    body = json.dumps({'message': message}).encode('utf-8')
    return b'POST /send HTTP/1.1\r\nContent-Length: ' + str(len(body)).encode() + b'\r\n\r\n' + body


class HandlerTest(unittest.TestCase):

    def post(self, message: str) -> tuple:
        '''sends message through the handler with the server mocked, returns (http reply, mocked nodes)'''
        sock = mock.Mock()
        sock.makefile.return_value = io.BytesIO(request(message))
        with mock.patch('network.nodes') as nodes:
            nodes.return_value.send_msg.return_value = 'result'
            web.handler(sock, ('127.0.0.1', 0), None)
        return b''.join(call.args[0] for call in sock.sendall.call_args_list), nodes

    def test_supported_query_is_sent_as_id(self):
        reply, nodes = self.post(web.network.QUERIES['Q3'])
        self.assertIn(b'200', reply.split(b'\r\n')[0])
        self.assertTrue(reply.endswith(b'{"response": "result"}'))
        nodes.return_value.send_msg.assert_called_once_with('Q3')

    def test_other_input_is_rejected_without_contacting_server(self):
        reply, nodes = self.post('ping')
        self.assertIn(web.network.REJECT.encode(), reply)
        nodes.return_value.send_msg.assert_not_called()

if __name__ == '__main__':
    unittest.main()
