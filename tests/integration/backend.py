"""Synthetic HTTPS responses for the isolated, unmodified client."""

import json
import ssl
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs


def game():
    icon = "https://retroachievements.org/Images/example.png"
    achievement = {
        "Title": "Example",
        "Description": "Synthetic",
        "Flags": 3,
        "Points": 5,
        "Author": "Tester",
        "BadgeName": "00000",
        "Created": 1600000000,
        "Modified": 1600000001,
    }
    return {
        "Success": True,
        "GameId": 1234,
        "Title": "Example",
        "ConsoleId": 21,
        "ImageIconUrl": icon,
        "RichPresenceGameId": 1234,
        "RichPresencePatch": "",
        "Sets": [
            {
                "AchievementSetId": 111,
                "GameId": 1234,
                "Title": None,
                "Type": "core",
                "ImageIconUrl": icon,
                "Achievements": [
                    {**achievement, "ID": i, "MemAddr": f"0xH{i * 16:06x}=1"} for i in range(1, 241)
                ],
                "Leaderboards": [],
            }
        ],
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        fields = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        route = fields["r"][0]
        print(route)
        if route == "login2":
            result = {
                "Success": True,
                "User": "Tester",
                "Token": "SyntheticToken",
                "Score": 0,
                "SoftcoreScore": 0,
                "Messages": 0,
                "Permissions": 1,
            }
        elif route == "achievementsets":
            time.sleep(1)  # Exercise WAIT and a second identification poll.
            result = game()
        else:
            self.send_error(400)
            return
        data = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


http = HTTPServer(("", 443), Handler)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain("/tmp/cert.pem", "/tmp/key.pem")
http.socket = context.wrap_socket(http.socket, server_side=True)
print("ready")
http.serve_forever()
