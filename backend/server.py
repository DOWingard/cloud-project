import network

print(f'Using {network.WILDCARD_BIND}:{network.PORT}')
server = network.nodes(network.WILDCARD_BIND,network.PORT).server()
