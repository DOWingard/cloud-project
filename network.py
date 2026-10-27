import socket


class nodes:
    '''
    Class for client-server functionality. Can be used to build either side of the application
    '''

    def __init__(self, serverIP: str, serverPort: int):
        '''
        class constructor
        '''
        self._errorHandler(serverIP, str)
        self._errorHandler(serverPort, int)

        self.bufSize = 4096 # reasonable for server response
        self.serverIP = serverIP
        self.serverPort = serverPort


            

    def server(self) -> None :
        '''
        network class instance of the server.

        Agrs:
        '''
        isUp = True

        # ensures its closed after, 'with' binds to __enter__ then calls __exit__ when
        # the 'with' block exits
        # socket defines __exit__ such that it calls close()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as TCPsocket:

            TCPsocket.bind(('localhost',self.serverPort))
            TCPsocket.listen(5) # same backlog size as class slides
            incomingSocket, incomingAddress = TCPsocket.accept()

            while isUp:
                
                userMessage = incomingSocket.recv(self.bufSize).decode('utf-8')
                response = self._processMessage(userMessage)
                incomingSocket.send(bytearray(response, encoding='utf-8'))

                isUp = False
            incomingSocket.close()
            print("Process finished with exit code 0")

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
        # TODO: Implement message processing
        response = message

        return response

    def client(self, message: str) -> None:
        '''
        network class instance of the client.

        Args: 
            message    (string)  : message user wants to send to server
            serverIP   (string)  : IPv4 address of the server
            serverPort (integer) : Port number of the server
        '''
        # Handle type errors with the helper
        self._errorHandler(message, str)


        completed = False 

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as TCPsocket:
            
            TCPsocket.connect((self.serverIP, self.serverPort))

            while not completed:

                TCPsocket.send(bytearray(message, encoding='utf-8'))
                response = TCPsocket.recv(self.bufSize).decode('utf-8')
                print(response)

                completed = True


    # Error handler     
    @staticmethod
    def _errorHandler(varToCheck, targetType: type) -> None:
        '''
        Checks if the variable is the correct type and throws if not

        We only need: int, string
        '''
        if not isinstance(varToCheck, targetType):
            raise TypeError(f"{varToCheck} must be {targetType} type")


    

            
        
        



