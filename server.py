import network

usrInput = input("\nType 'live' to bind to external port, otherwise local test:\n\n")

if usrInput == 'live':  
    print(f'Using {network.IP_ADDRESS}:{network.PORT}')
    server = network.nodes(network.IP_ADDRESS,network.PORT).server()
else:
    print(f'Using {network.IP_ADDRESS_TEST}:{network.PORT_TEST}')
    server = network.nodes(network.IP_ADDRESS_TEST,network.PORT_TEST).server()