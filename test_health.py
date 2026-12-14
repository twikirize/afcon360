import urllib.request
import socket

socket.setdefaulttimeout(5)
try:
    resp = urllib.request.urlopen("http://localhost:5000/api/health/ping", timeout=5)
    print(resp.getcode(), resp.read())
except Exception as e:
    print(f"Error: {e}")