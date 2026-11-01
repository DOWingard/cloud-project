# Instructions for Users

In order to run the client and server, run:

```bash
python client.py
# or
python server.py
```
Both of them will request user input for the IP address, then the Port and they are cast as string and integer respectively:

```bash
Input IP: <enter IP address>
```
```bash
input Port: <enter Port address>
```
If successful, the client and server will print a success message and the IP:Port, otherwise they will throw an error.


## Local testing
For local testing, use ```localhost``` for the IP and any desired port number, typically ```8000```, starting first the server then the client. Once they are both connected to the same IP:Port, you can send any number of messages you want from the client and the server will respond with the same message, capitalized.

## Live Use
For live use, start whichever node you are responsible for, client or server. 

**Server:** Use the IP ```0.0.0.0``` and select whichever internal port you selected. For example, if you bound the external port ```8000``` with internal port ```8080```, you would use port ```8080``` which would receive data from the external ```8000```, the port the client would connect to with your public IP address. 

**Client:** Use the public IP and port provided by the owner of the server. If the server is already listening, the client will connect to it and you will be ready to send messages.