import sys
sys.path.insert(0, "/app")
from app.geo.config import load_geo_config
from app.geo.providers.valhalla import ValhallaRouter
from app.geo.interfaces import GeoPoint
import requests
import traceback

config = load_geo_config()
router = ValhallaRouter(config.valhalla)
origin = GeoPoint(latitude=0.3476, longitude=32.5825)
dest = GeoPoint(latitude=-1.286389, longitude=36.817223)

# Test the route method step by step
url = "http://valhalla:8002/route"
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
print("Trip status:", trip.get("status"))
print("Trip units:", trip.get("units"))

# Now test the actual route method with detailed tracing
try:
    route = router.route(origin, dest)
    print("Route:", route)
    if route:
        print("Resolved:", route.resolved)
        print("Distance:", route.distance_m)
        print("Duration:", route.duration_s)
        print("Geometry points:", len(route.geometry) if route.geometry else 0)
    else:
        print("Route is None")
except Exception as e:
    print("Exception:", e)
    import traceback
    traceback.print_exc()