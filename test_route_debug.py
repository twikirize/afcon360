import sys
sys.path.insert(0, "/app")
from app.geo.config import load_geo_config
from app.geo.providers.valhalla import ValhallaRouter
from app.geo.interfaces import GeoPoint
import requests

config = load_geo_config()
router = ValhallaRouter(config.valhalla)
origin = GeoPoint(latitude=0.3476, longitude=32.5825)
dest = GeoPoint(latitude=-1.286389, longitude=36.817223)

# Test the route method step by step
url = router.config.base_url.rstrip("/") + "/route"
payload = {
    "locations": [
        {"lat": origin.latitude, "lon": origin.longitude},
        {"lat": dest.latitude, "lon": dest.longitude},
    ],
    "costing": "auto",
    "units": "kilometers",
}

print("Testing URL:", url)
response = requests.post(url, json=payload, timeout=10)
print("Response status:", response.status_code)
data = response.json()
trip = data.get("trip", {})
print("Trip:", trip)
print("Trip status:", trip.get("status"))
print("Trip status type:", type(trip.get("status")))
print("Trip status in (0, '0'):", trip.get("status") in (0, "0"))
print("Trip units:", trip.get("units"))
print("Data units:", data.get("units"))
summary = trip.get("summary", {})
print("Summary:", summary)
print("Trip units:", trip.get("units"))
units = trip.get("units", data.get("units")) or "kilometers"
print("units variable:", units)
print("_is_kilometres(units):", "True" if units in ("kilometers", "kilometres", "km") else "False")