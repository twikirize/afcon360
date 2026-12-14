import sys
sys.path.insert(0, "/app")
import requests
import json

url = "http://valhalla:8002/route"
payload = {
    "locations": [
        {"lat": 0.3476, "lon": 32.5825},
        {"lat": -1.286389, "lon": 36.817223},
    ],
    "costing": "auto",
    "units": "kilometers",
}

response = requests.post(url, json=payload, timeout=10)
data = response.json()
trip = data.get("trip", {})
legs = trip.get("legs", [])
if legs:
    shape = legs[0].get("shape")
    print("Shape:", shape[:100] + "..." if len(shape) > 100 else shape)
    print("Shape length:", len(shape))