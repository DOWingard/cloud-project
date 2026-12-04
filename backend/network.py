import os
import socket
import sys
from datetime import datetime, timedelta, timezone

import cache

# The server address clients connect to comes from the SERVER_HOST environment variable
WILDCARD_BIND="0.0.0.0"
PORT=6767
END = b'\x00' # sent after every reply so the client knows the reply is done, long replies arrive in pieces
CLIENT_TIMEOUT = 10 # seconds the server waits for a client's message before it drops the connection

# The only three queries the server answers, the client sends the id (Q1, Q2 or Q3)
QUERIES = {
    'Q1': 'What is the average moisture inside our kitchen fridges in the past hours, week and month?',
    'Q2': 'What is the average water consumption per cycle across our smart dishwashers in the past hour, week and month?',
    'Q3': 'Which house consumed more electricity in the past 24 hours, and by how much?',
}
REJECT = 'Sorry, this query cannot be processed. Please try one of the supported queries.'

VOLTS = 120                                 # assumed US outlet voltage, watts = amps x volts
HOURS_PER_READING = 1 / 60                  # every sensor sends one reading a minute
LITERS_TO_GALLONS = 0.264172                # the cache stores water in liters, Q2 shows gallons
PST = timezone(timedelta(hours=-8), 'PST')  # fixed UTC-8, all results are shown in PST
WINDOWS = [('Past hour', 60), ('Past week', 7 * 24 * 60), ('Past month', 30 * 24 * 60)] # Q1 and Q2, in minutes

CACHE = cache.sensor_cache() # filled from the databases by server() before it accepts clients


def to_pst(time: datetime) -> str:
    '''
    Formats a time in PST for the user

    Args:

        time (datetime) : any timezone aware time, the database returns UTC

    Returns:

        string : e.g. '2026-11-30 12:46 PM PST'
    '''
    return time.astimezone(PST).strftime('%Y-%m-%d %I:%M %p PST')


def average(total: float, count: int, unit: str) -> str:
    '''
    Formats an average for display

    Args:

        total (float)  : sum of the readings
        count (int)    : number of readings
        unit  (string) : unit added after the number

    Returns:

        string : e.g. '1.92 gal (60 readings)', or 'no data' if there are no readings
    '''
    if count == 0:
        return 'no data'
    return f'{total / count:.2f} {unit} ({count} readings)'


def as_of(store) -> str:
    '''
    Says how fresh the cached data is

    Args:

        store (sensor_cache) : the server's cache

    Returns:

        string : e.g. 'As of 2026-11-30 12:46 PM PST (cache refreshes every 60 min)'
    '''
    now = datetime.fromtimestamp(store.now_minute * 60, timezone.utc)
    return f'As of {to_pst(now)} (cache refreshes every {cache.CACHE_REFRESH_MINUTES} min)'


def owner(house: str) -> str:
    '''
    Says whose house a house is

    Args:

        house (string) : house name, e.g. 'House A'

    Returns:

        string : the owner from HOUSES, or the house name if HOUSES doesn't list one
    '''
    return cache.HOUSES.get(house, {}).get('owner', house)


def house_label(house: str) -> str:
    '''
    Names a house with its owner for the replies

    Args:

        house (string) : house name, e.g. 'House A'

    Returns:

        string : e.g. 'House A (Derek)', the house name alone if it has no owner
    '''
    name = owner(house)
    return f'{house} ({name})' if name != house else house


def source_notes(store) -> list:
    '''
    Says whose house each house is and which database its data came from. The local database is
    the one belonging to the house running this server

    Args:

        store (sensor_cache) : the server's cache

    Returns:

        list : lines of text, e.g. "  House B (Leon): Leon's database (not shared into Derek's database yet)"
    '''
    local = owner(cache.LOCAL_HOUSE)
    notes = ['Data sources:']
    for house in store.trees:
        name = owner(house)
        label = house_label(house)
        share_start = store.share_start.get(house)
        if house == cache.LOCAL_HOUSE:
            notes.append(f"  {label}: {name}'s database, the house running this server")
        elif share_start is None:
            notes.append(f"  {label}: {name}'s database (not shared into {local}'s database yet)")
        else:
            notes.append(f"  {label}: {name}'s database before {to_pst(share_start)}, shared copy in {local}'s database after")
    return notes


def quality_notes(store, kind: str, minutes: int, span: str) -> list:
    '''
    Says how many of each house's readings were flagged by the gross range test (QARTOD). SUSPECT
    readings are outside the range their sensor was set to in the metadata and are kept, FAIL readings
    are physically impossible (or sent while a sensor switched units) and are left out

    Args:

        store   (sensor_cache) : the server's cache
        kind    (string)       : 'moisture', 'water' or 'current'
        minutes (int)          : window the counts cover, the reply's longest
        span    (string)       : that window in words, e.g. 'past month'

    Returns:

        list : lines of text, e.g. "  House B (Leon): 12 suspect (kept), 3 fail (left out)"
    '''
    notes = [f'Data quality, {span} (gross range test: suspect = outside the sensor\'s configured range, kept; '
             'fail = physically impossible, left out):']
    for house in store.trees:
        suspect, fail = store.quality(house, kind, minutes)
        notes.append(f'  {house_label(house)}: {suspect} suspect, {fail} fail')
    return notes


def average_report(store, title: str, unit: str, kind: str, scale: float = 1.0) -> str:
    '''
    Builds the reply for Q1 and Q2: the average per house and for all houses together, over the
    past hour, week and month

    Args:

        store (sensor_cache) : the server's cache
        title (string)       : first line of the reply, says what is measured and how
        unit  (string)       : unit shown after each average
        kind  (string)       : 'moisture' or 'water'
        scale (float)        : multiplies the cached unit into the shown one, e.g. liters to gallons

    Returns:

        string : reply text for the client
    '''
    lines = [title, as_of(store), '']
    for window_name, minutes in WINDOWS:
        all_sum = 0.0
        all_count = 0
        line = window_name + ':'
        for house in store.trees:
            total, count = store.window(house, kind, minutes)
            total = total * scale
            all_sum += total
            all_count += count
            line += f'  {house_label(house)} {average(total, count, unit)} |'
        lines.append(line + f'  All houses {average(all_sum, all_count, unit)}')
    longest_name, longest = max(WINDOWS, key=lambda w: w[1])
    return '\n'.join(lines + [''] + quality_notes(store, kind, longest, longest_name.lower()) + [''] + source_notes(store))


def electricity_report(store) -> str:
    '''
    Builds the reply for Q3: electricity used by each house in the past 24 hours. Each reading
    stands for one minute, so kWh = sum of all of the house's amp readings x 120 V x 1/60 h / 1000

    Args:

        store (sensor_cache) : the server's cache

    Returns:

        string : reply text for the client, per house and the difference
    '''
    lines = ['Electricity used in the past 24 hours (kWh = sum of minute readings in amps x 120 V x 1/60 h / 1000)', as_of(store), '']
    totals = [] # (kWh, house) for every house with data
    for house in store.trees:
        total, count = store.window(house, 'current', 24 * 60)
        kwh = total * VOLTS * HOURS_PER_READING / 1000
        lines.append(f'  {house_label(house)}: {kwh:.2f} kWh ({count} readings)')
        if count > 0:
            totals.append((kwh, house))

    totals.sort(reverse=True) # highest first
    if len(totals) >= 2:
        diff = totals[0][0] - totals[1][0]
        lines.append(f'\n{house_label(totals[0][1])} used more electricity than {house_label(totals[1][1])}, by {diff:.2f} kWh ({diff / totals[1][0] * 100:.1f}% more)')
    else:
        lines.append('\nCannot compare, fewer than two houses have electricity data')
    return '\n'.join(lines + [''] + quality_notes(store, 'current', 24 * 60, 'past 24 hours') + [''] + source_notes(store))


class nodes:
    '''
    Class for client-server functionality. Can be used to build either side of the application
    '''

    def __init__(self, serverIP: str, serverPort: int):
        '''
        class constructor

        Args:
            serverIP   (str) : IPv4 address, throws if not a string
            serverPort (int) : Forwarded port number, throws if not integer
        '''
        self._errorHandler(serverIP, str)
        self._errorHandler(serverPort, int)

        self.bufSize = 4096 # reasonable for server response
        self.serverIP = serverIP
        self.serverPort = serverPort


            

    def server(self) -> None :
        '''
        network class instance of the server.
        '''
        for house in cache.HOUSES: # every house's database is needed, the server can't answer without them
            if not os.environ.get(cache.HOUSES[house]['url']):
                print(f"{cache.HOUSES[house]['url']} environment variable is not set ({house})")
                sys.exit(1)
        try:
            CACHE.load() # the past month, before any client is accepted
        except Exception as e:
            print(f'could not load the cache from the databases: {e}')
            sys.exit(1)
        CACHE.start_background_refresh() # new readings every minute, off the query path

        # ensures its closed after, 'with' binds to __enter__ then calls __exit__ when
        # the 'with' block exits
        # socket defines __exit__ such that it calls close()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as TCPsocket:
            TCPsocket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                TCPsocket.bind((self.serverIP, self.serverPort))
            except OSError as e:
                print(f"Server failed to bind to {self.serverIP}:{self.serverPort}: {e}")
                sys.exit(1)
            print(f"Bind to {self.serverIP}:{self.serverPort} successful\n")
            TCPsocket.listen(5)
            isUp = True

            while isUp:                                    # one iteration per client, one message per connection
                incomingSocket, incomingAddress = TCPsocket.accept()
                print(f"Client connected: {incomingAddress}")
                with incomingSocket:                       # closes the connection when the block ends, right after the reply
                    incomingSocket.settimeout(CLIENT_TIMEOUT) # a client that connects and sends nothing can't block the others
                    try:
                        data = incomingSocket.recv(self.bufSize)
                        if not data:                       # empty bytes = client closed without sending anything
                            print(f"Client disconnected without a message: {incomingAddress}")
                        else:
                            userMessage = data.decode('utf-8', errors='replace').strip() # bytes that aren't text (e.g. https sent to this port) become '?' instead of crashing the server
                            print(userMessage)
                            if userMessage == 'exit':
                                incomingSocket.sendall(b'shutting down the server' + END)
                                isUp = False
                            else:
                                incomingSocket.sendall(self._processMessage(userMessage).encode('utf-8') + END)
                    except TimeoutError:
                        print(f"Client {incomingAddress} sent nothing for {CLIENT_TIMEOUT} s, closing the connection")
                    except OSError as e:
                        print(f"Connection error with {incomingAddress}: {e}")

            print("Process finished with exit code 0")


    def client(self) -> None:
        '''
        network class instance of the client
        sends any number of messages, one connection per message, until the server confirms it is shutting down 
        or the user interrupts.
        '''

        while True:
            try:
                message = input("type a message to send to the server:\n\n")
            except (EOFError, KeyboardInterrupt):
                print("\nClient stopped")
                break

            if not message.strip():   # the server sends no reply to a blank message
                continue

            try:
                response = self.send_msg(message)
            except OSError as e:
                print(f"Could not reach server at {self.serverIP}:{self.serverPort}: {e}")
                continue

            print(response)
            if response == 'shutting down the server':
                break


    def send_msg(self, message: str, timeout: float = 30.0) -> str:
        '''
        Sends a single message instead of terminal implementation in client

        Args:

            message (string) : message to send
            timeout (float)  : timeout before throws no response

        returns:

            decoded reply from server
        '''

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as TCPsocket:
            TCPsocket.settimeout(timeout)
            TCPsocket.connect((self.serverIP, self.serverPort))
            TCPsocket.sendall((message + "\n").encode('utf-8'))
            reply = b''
            while not reply.endswith(END): # a long reply arrives in several chunks
                chunk = TCPsocket.recv(self.bufSize)
                if not chunk:
                    raise ConnectionError("server closed the connection without replying")
                reply += chunk
        return reply[:-len(END)].decode('utf-8')


    # process message string
    @staticmethod
    def _processMessage(message: str) -> str:
        '''
        Processes the client message for the server response

        Args:

            message (string) : incoming client message

        Returns:

            string : query result, or the rejection message for anything but a query id
        '''
        message = message.strip().upper() # accepts q1 as well as Q1
        if message not in QUERIES:
            return REJECT # anything that isn't one of the three query ids
        try:
            CACHE.update() # pulls in new readings first if the cache is older than the refresh interval
            if message == 'Q1':
                return average_report(CACHE, 'Average moisture in our kitchen fridges (volt sensors: % = volts / max volts x 100)', '%', 'moisture')
            if message == 'Q2':
                return average_report(CACHE, 'Average water per dishwasher cycle (each one-minute reading counts as a cycle, L/min x 1 min = L, '
                                      'liters x 0.264172 = gallons)', 'gal', 'water', LITERS_TO_GALLONS)
            return electricity_report(CACHE) # Q3
        except Exception as e: # reply with the error instead of crashing the server
            print(f'query {message} failed: {e}')
            return f'The server could not answer this query: {e}'





    # Error handler     
    @staticmethod
    def _errorHandler(varToCheck, targetType: type) -> None:
        '''
        Checks if the variable is the correct type and throws if not

        We only need: int, string

        Args: 

            varsToCheck (any)  : any input variable to typecheck
            targetType  (type) : target type

        Returns:

            None : only throws on type mismatch 
        '''
        if not isinstance(varToCheck, targetType):
            raise TypeError(f"{varToCheck} must be {targetType} type")


    

            
        
        



