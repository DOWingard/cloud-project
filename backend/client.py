import network 
import os
import sys

host = os.environ.get('SERVER_HOST')
host = '35.239.119.31'
if not host:
    print('SERVER_HOST environment variable is not set')
    sys.exit(1)

print(f'Using {host}:{network.PORT}')
client = network.nodes(host,network.PORT).client()

