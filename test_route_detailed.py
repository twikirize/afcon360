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

try:
    trip_data = data["trip"]
    if not isinstance(trip_data, dict) or trip_data.get("status", 0) not in (0, "0"):
        raise ValueError("Valhalla route did not succeed")
    summary = trip_data["summary"]
    units = trip_data.get("units", data.get("units")) or "kilometers"
    print("Units:", units)

    distance_m = summary["length"] * 1000
    duration_s = summary["time"]
    print("Distance:", distance_m)
    print("Duration:", duration_s)

    geometry = []
    legs = trip_data.get("legs")
    print("Legs:", len(legs) if legs else 0)
    
    for leg_idx, leg in enumerate(legs or []):
        print(f"Leg {leg_idx}:")
        if not isinstance(leg, dict):
            print("  Invalid leg (not dict)")
            continue
        shape = leg.get("shape")
        print(f"  Shape length: {len(shape) if shape else 0}")
        if not isinstance(shape, str) or not shape:
            print("  Invalid shape")
            continue
        
        # Test decode
        from app.geo.providers.valhalla import _decode_polyline
        try:
            points = _decode_polyline(shape, precision=6)
            print(f"  Decoded points: {len(points)}")
        except Exception as e:
            print(f"  Decode error: {e}")
            import traceback
            traceback.print_exc()
            continue
        
        # Test validation
        for point_idx, (lat, lng) in enumerate(points):
            try:
                from app.geo.providers.valhalla import ValhallaRouter
                router = ValhallaRouter.__new__(ValhallaRouter)
                point = GeoPoint(latitude=lat, longitude=lng)
                router._validate_point(point, "route_geometry")
                print(f"  Point {point_idx} validated")
            except Exception as e:
                print(f"  Point {point_idx} validation failed: {e}")
                import traceback
                traceback.print_exc()
            
            # Only test first 3 points
            if point_idx >= 2:
                break
        
        break  # Only test first leg

except Exception as e:
    print("Exception:", e)
    traceback.print_exc()