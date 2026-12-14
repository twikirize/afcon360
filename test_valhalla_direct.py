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
print("Testing direct API call to:", url)
print("Payload:", payload)

try:
    response = requests.post(url, json=payload, timeout=10)
    print("Response status:", response.status_code)
    print("Response:", response.text[:500])
    if response.status_code == 200:
        data = response.json()
        trip = data.get("trip", {})
        summary = trip.get("summary", {})
        print("Trip keys:", list(trip.keys()))
        print("Trip status:", trip.get("status"))
        print("Trip status type:", type(trip.get("status")))
        print("Trip status in (0, '0'):", trip.get("status") in (0, "0"))
        print("Summary:", summary)
        print("Units in trip:", trip.get("units"))
        print("Units in data:", data.get("units"))
        if trip and summary:
            print(f"Distance: {summary.get('length')} km")
            print(f"Duration: {summary.get('time')} s")
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()