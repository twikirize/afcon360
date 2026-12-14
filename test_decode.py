import sys
sys.path.insert(0, "/app")
from app.geo.providers.valhalla import _decode_polyline

# Test with a known shape from the API response
# From the earlier test, we saw the shape in the response
shape = "your_shape_here"
try:
    result = _decode_polyline(shape, precision=6)
    print("Result:", result)
except Exception as e:
    print("Error:", e)
    import traceback
    traceback.print_exc()