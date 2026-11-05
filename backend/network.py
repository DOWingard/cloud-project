import socket
import sys

# The server address clients connect to comes from the SERVER_HOST environment variable
WILDCARD_BIND="0.0.0.0"
PORT=6767

class nodes:
    '''
    Class for client-server functionality. Can be used to build either side of the application
    '''

    def __init__(self, serverIP: str, serverPort: int):
        '''
        class constructor

        Args:
            serverIP   (str) : IPv4 address, throws if not a string
            serverPort (int) : Forwarded port number, throws if not integer
        '''
        self._errorHandler(serverIP, str)
        self._errorHandler(serverPort, int)

        self.bufSize = 4096 # reasonable for server response
        self.serverIP = serverIP
        self.serverPort = serverPort


            

    def server(self) -> None :
        '''
        network class instance of the server.
        '''

        # ensures its closed after, 'with' binds to __enter__ then calls __exit__ when
        # the 'with' block exits
        # socket defines __exit__ such that it calls close()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as TCPsocket:
            TCPsocket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                TCPsocket.bind((self.serverIP, self.serverPort))
            except OSError as e:
                print(f"Server failed to bind to {self.serverIP}:{self.serverPort}: {e}")
                sys.exit(1)
            print(f"Bind to {self.serverIP}:{self.serverPort} successful\n")
            TCPsocket.listen(5)
            isUp = True

            while isUp:                                    # outer loop: one iteration per client
                incomingSocket, incomingAddress = TCPsocket.accept()
                print(f"Client connected: {incomingAddress}")
                with incomingSocket:                       # closes the connection when the block ends
                    try:
                        while True:                        # inner loop: one iteration per message
                            data = incomingSocket.recv(self.bufSize)
                            if not data:                   # empty bytes = client closed the connection
                                print(f"Client disconnected: {incomingAddress}")
                                break
                            userMessage = data.decode('utf-8').strip()
                            print(userMessage)
                            if userMessage == 'exit':
                                incomingSocket.send(b'shutting down the server')
                                isUp = False
                                break
                            incomingSocket.send(self._processMessage(userMessage).encode('utf-8'))
                    except OSError as e:
                        print(f"Connection error with {incomingAddress}: {e}")

            print("Process finished with exit code 0")


    def client(self) -> None:
        '''
        network class instance of the client
        sends any number of messages, one connection per message, until the server confirms it is shutting down 
        or the user interrupts.
        '''

        while True:
            try:
                message = input("type a message to send to the server:\n\n")
            except (EOFError, KeyboardInterrupt):
                print("\nClient stopped")
                break

            if not message.strip():   # the server sends no reply to a blank message
                continue

            try:
                response = self.send_msg(message)
            except OSError as e:
                print(f"Could not reach server at {self.serverIP}:{self.serverPort}: {e}")
                continue

            print(response)
            if response == 'shutting down the server':
                break


    def send_msg(self, message: str, timeout: float = 5.0) -> str:
        '''
        Sends a single message instead of terminal implementation in client

        Args:

            message (string) : message to send
            timeout (float)  : timeout before throws no response

        returns:

            decoded reply from server
        '''

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as TCPsocket:
            TCPsocket.settimeout(timeout)
            TCPsocket.connect((self.serverIP, self.serverPort))
            TCPsocket.sendall((message + "\n").encode('utf-8'))
            reply = TCPsocket.recv(self.bufSize)
        if not reply:
            raise ConnectionError("server closed the connection without replying")
        return reply.decode('utf-8')


    # process message string
    @staticmethod
    def _processMessage(message: str) -> str:
        '''
        Processes the client message for the server response

        Args:

            message (string) : incoming client message

        Returns:

            string : message for the server to return to client
        '''
        response = message.upper() # convert string message to uppercase

        return response





    # Error handler     
    @staticmethod
    def _errorHandler(varToCheck, targetType: type) -> None:
        '''
        Checks if the variable is the correct type and throws if not

        We only need: int, string

        Args: 

            varsToCheck (any)  : any input variable to typecheck
            targetType  (type) : target type

        Returns:

            None : only throws on type mismatch 
        '''
        if not isinstance(varToCheck, targetType):
            raise TypeError(f"{varToCheck} must be {targetType} type")


    

            
        
        



