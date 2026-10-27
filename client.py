from network import nodes


message = 'It smells like updog in here'
client = nodes('localhost',8000).client(message)
