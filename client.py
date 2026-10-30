import network


usrInput = input("\nType 'live' to connect to external address, otherwise local test:\n\n")

if usrInput == 'live':  
    print(f'Using {network.IP_ADDRESS}:{network.PORT}')
    client = network.nodes(network.IP_ADDRESS,network.PORT).client()
else:
    print(f'Using {network.IP_ADDRESS_TEST}:{network.PORT_TEST}')
    client = network.nodes(network.IP_ADDRESS_TEST,network.PORT_TEST).client()
