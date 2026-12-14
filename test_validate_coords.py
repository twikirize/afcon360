import sys
sys.path.insert(0, "/app")
from app.utils.validators import TransportValidators
import re

print("COORDINATE_REGEX:", TransportValidators.COORDINATE_REGEX)

test_coords = [
    (0.3476, 32.5825),
    (-1.286389, 36.817223),
    (0.347596, 32.582377),
    (0.347659, 32.582366),
    (-1.300158, 32.571521),
    (0.631433, 36.824421),
]

for lat, lng in test_coords:
    result = TransportValidators.validate_coordinates(lat, lng)
    lat_str = str(float(lat))
    lng_str = str(float(lng))
    lat_match = re.match(r'^-?\d+(\.\d+)?$', lat_str)
    lng_match = re.match(r'^-?\d+(\.\d+)?$', lng_str)
    print(f"({lat}, {lng}) -> valid={result}, lat_match={lat_match}, lng_match={lng_match}")