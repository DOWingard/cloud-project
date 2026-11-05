'''
Checks that web.py's HTTP handler accepts a well-formed POST /send and returns the server's reply.
'''
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'backend'))

with mock.patch.dict('os.environ', {'SERVER_HOST': '10.9.8.7'}):
    import web

REQUEST = (b'POST /send HTTP/1.1\r\n'
           b'Content-Length: 19\r\n'
           b'\r\n'
           b'{"message": "ping"}')


class HandlerTest(unittest.TestCase):

    def test_valid_post(self):
        sock = mock.Mock()
        sock.makefile.return_value = io.BytesIO(REQUEST)

        with mock.patch('network.nodes') as nodes:
            nodes.return_value.send_msg.return_value = 'pong'
            web.handler(sock, ('127.0.0.1', 0), None)

        reply = b''.join(call.args[0] for call in sock.sendall.call_args_list)
        self.assertIn(b'200', reply.split(b'\r\n')[0])
        self.assertTrue(reply.endswith(b'{"response": "pong"}'))
        nodes.return_value.send_msg.assert_called_once_with('ping')


if __name__ == '__main__':
    unittest.main()
