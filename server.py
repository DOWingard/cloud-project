from network import nodes

IP_ADDRESS = str(input("\nInput IP: "))
PORT = int(input("\nInput Port: "))

print(f'Using {IP_ADDRESS}:{PORT}')
server = nodes(IP_ADDRESS,PORT).server()
