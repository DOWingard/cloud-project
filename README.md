# Cloud Web Service

```text
+--------------------------------------------------------------+
|   333333333333333     222222222222222    77777777777777777   |
|  3:::::::::::::::33  2:::::::::::::::22  7::::::::::::::::7  |
|  3::::::33333::::::3 2::::::222222:::::2 7::::::::::::::::7  |
|  3333333     3:::::3 2222222     2:::::2 777777777777:::::7  |
|              3:::::3             2:::::2            7::::7   |
|              3:::::3             2:::::2           7::::7    |
|      33333333:::::3       2222222:::::2           7::::7     |
|      3:::::::::::3     222:::::::::::2           7::::7      |
|      33333333:::::3   2::::::22222222           7::::7       |
|              3:::::3 2::::::2                  7::::7        |
|              3:::::3 2:::::2                  7::::7         |
|              3:::::3 2:::::2                 7::::7          |
|  3333333     3:::::3 2:::::2       222222   7::::7           |
|  3::::::33333::::::3 2::::::2222222:::::2  7::::7            |
|  3:::::::::::::::33  2::::::::::::::::::  7::::7             |
|   333333333333333    2222222222222222222 777777              |
+--------------------------------------------------------------+
```

## Public IP with web page
```bash
35.224.55.138
```

Cloud webservice demo for class.

TODO: Make it do actual stuff and things of the *cool* variety

## Nodes class
This contains the client and the server
* nodes.client(): simple terminal communication to server through TCP, 'exit' shuts down both client and server
* nodes.server(): sets server up to `0.0.0.0:Port` to listen for incoming messages, responds with them all caps, unless message is `exit`, in which case it sends `shutting down the server`, which triggers client to shut down, and it exits.

## Client/Server
These simple call the nodes.client()/server() with the `IP:Port`

## Web Server
I removed IIS (the microslopware) because I am using web.py which is just a simple webserver to handle http and facilitate the communication to the server through the front end at frontend/index.html

## CI/CD
Deploys via github actions using 2 actions-runners, one in each windows VM. Server deploys to one, client with webserver and front end deploy to the other. They communicate over private IP on their subnet `10.128.0.0/20`. Workflow runs testing/ directory on server deploy because that comes first, then deploys client. Both deploys pull recent repo from github to the server then run the deploy scripts. In Deploy/ the scripts are each called on the respective VM's. Server is set up to listen to `0.0.0.0:6767` and the client is set up to communicate to `SERVER_HOST:6767`, with a web service at `127.0.0.1:80` so we have full stack communication from front end, through the nodes.send_msg() which acts as a TCP client, to the server. The client can still be used for terminal communciation.