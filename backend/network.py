import socket


PRIVATE_IP="10.128.0.3"
PUBLIC_IP="35.224.55.138"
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
        isUp = True

        # ensures its closed after, 'with' binds to __enter__ then calls __exit__ when
        # the 'with' block exits
        # socket defines __exit__ such that it calls close()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as TCPsocket:
            TCPsocket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                TCPsocket.bind((self.serverIP,self.serverPort))
            except:
                print(f"Server failed to bind to {self.serverIP}:{self.serverPort}")
                return
            print(f"Bind to {self.serverIP}:{self.serverPort} successful\n")
            TCPsocket.listen(5) # same backlog size as class slides
            incomingSocket, incomingAddress = TCPsocket.accept()

            while isUp:
                
                userMessage = incomingSocket.recv(self.bufSize).decode('utf-8')
                print(userMessage)
                if userMessage == 'exit':
                    response = 'shutting down the server'
                else:    
                    response = self._processMessage(userMessage)
                incomingSocket.send(bytearray(response, encoding='utf-8'))

                if userMessage == 'exit':
                    isUp = False

            incomingSocket.close()
            print("Process finished with exit code 0")



    def client(self) -> None:
        '''
        network class instance of the client.
        '''

        completed = False 

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as TCPsocket:
            
            try: 
                TCPsocket.connect((self.serverIP, self.serverPort))
            except:
                print(f"Client could not connect to server at {self.serverIP}:{self.serverPort}")
                return
            print(f"Connection to {self.serverIP}:{self.serverPort} successful\n")

            while not completed:
                message = input("type a message to send to the server:\n\n")
                TCPsocket.send(bytearray(message+"\n", encoding='utf-8'))
                response = TCPsocket.recv(self.bufSize).decode('utf-8') 
                print(response)
                if response == 'shutting down the server':
                    completed = True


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
        '''
        if not isinstance(varToCheck, targetType):
            raise TypeError(f"{varToCheck} must be {targetType} type")


    

            
        
        



