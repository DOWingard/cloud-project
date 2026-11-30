from dotenv import load_dotenv
import network

load_dotenv() # .env load

print(f'Using {network.WILDCARD_BIND}:{network.PORT}')
server = network.nodes(network.WILDCARD_BIND,network.PORT).server()
