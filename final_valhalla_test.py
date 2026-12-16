import sys
sys.path.insert(0, "/app")
from app.geo.config import load_geo_config
from app.geo.providers.valhalla import ValhallaRouter
from app.geo.interfaces import GeoPoint

config = load_geo_config()
router = ValhallaRouter(config.valhalla)
origin = GeoPoint(latitude=0.3476, longitude=32.5825)
dest = GeoPoint(latitude=-1.286389, longitude=36.817223)
route = router.route(origin, dest)
if route and route.resolved:
    print(f"Resolved: True")
    print(f"Distance: {route.distance_m} meters")
    print(f"Duration: {route.duration_s} seconds")
else:
    print("Resolved: False")
    sys.exit(1)