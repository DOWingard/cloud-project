from network import nodes

message = input("type a message to send to the server:\n")
client = nodes('localhost',8000).client(message)
