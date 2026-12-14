import sys
sys.path.insert(0, "/app")
from app.geo.providers.valhalla import _decode_polyline

# Get the shape from the API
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
data = response.json()
trip = data.get("trip", {})
legs = trip.get("legs", [])
if legs:
    shape = legs[0].get("shape")
    print("Shape length:", len(shape))
    
    # Test decode
    try:
        result = _decode_polyline(shape, precision=6)
        print("Decoded points:", len(result))
        print("First 5 points:", result[:5])
        print("Last 5 points:", result[-5:])
    except Exception as e:
        print("Error:", e)
        import traceback
        traceback.print_exc()