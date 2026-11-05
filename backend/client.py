import network 


print(f'Using {network.PRIVATE_IP}:{network.PORT}')
client = network.nodes(network.PRIVATE_IP,network.PORT).client()

