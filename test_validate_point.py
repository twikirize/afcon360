import sys
sys.path.insert(0, "/app")
from app.geo.providers.valhalla import ValhallaRouter
from app.geo.interfaces import GeoPoint

# Test _validate_point directly
router = ValhallaRouter.__new__(ValhallaRouter)
point = GeoPoint(latitude=0.3476, longitude=32.5825)
try:
    ValhallaRouter._validate_point(point, "test")
    print("Validation passed")
except Exception as e:
    print("Validation failed:", e)
    import traceback
    traceback.print_exc()