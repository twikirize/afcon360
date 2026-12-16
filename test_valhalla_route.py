import sys
sys.path.insert(0, "/app")
import requests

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
print("Response status:", response.status_code)
print("Response:", response.text[:500])
if response.status_code == 200:
    data = response.json()
    trip = data.get("trip", {})
    summary = trip.get("summary", {})
    print("Distance:", summary.get("length"), "km")
    print("Duration:", summary.get("time"), "s")