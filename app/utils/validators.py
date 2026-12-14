#app/utils/validators.py
"""
Transport Module Validators
Data validation and sanitization for AFCON360 Transport
"""
import re
import json
import logging
from datetime import datetime, date, timedelta
from typing import Dict, List, Any, Optional, Tuple, Union
from decimal import Decimal, InvalidOperation
from flask import current_app

# Import phonenumbers with fallback
try:
    import phonenumbers
    PHONENUMBERS_AVAILABLE = True
except ImportError:
    phonenumbers = None
    PHONENUMBERS_AVAILABLE = False
    logging.warning("phonenumbers package not available - phone validation will be limited")

# Import email_validator with fallback
try:
    from email_validator import validate_email, EmailNotValidError
    EMAIL_VALIDATOR_AVAILABLE = True
except ImportError:
    validate_email = None
    EmailNotValidError = Exception
    EMAIL_VALIDATOR_AVAILABLE = False
    logging.warning("email-validator package not available - email validation will be limited")

from app.utils.exceptions import ValidationError


class TransportValidators:
    """Transport-specific validation utilities"""

    # Regex patterns
    PHONE_REGEX = r'^\+?[1-9]\d{1,14}$'  # E.164 format
    LICENSE_REGEX = r'^[A-Z0-9]{6,20}$'  # Driver license format
    PLATE_REGEX = r'^[A-Z0-9\s\-]{5,15}$'  # Vehicle plate format
    VAT_REGEX = r'^[A-Z0-9]{9,15}$'  # VAT/TIN format
    COORDINATE_REGEX = r'^-?\d+(\.\d+)?$'  # Latitude/Longitude

    # Country codes for AFCON (African Cup of Nations)
    AFCON_COUNTRIES = {
        'CM', 'SN', 'NG', 'EG', 'DZ', 'MA', 'TN', 'GH', 'CI', 'ML',
        'BF', 'GN', 'RW', 'ZW', 'GA', 'CG', 'CD', 'BI', 'ET', 'KE'
    }

    @staticmethod
    def validate_driver_registration(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Validate driver registration data.

        Args:
            data: Driver registration data

        Returns:
            Tuple of (is_valid, error_messages)
        """
        errors = []

        # Required fields
        required_fields = [
            'full_name', 'license_number', 'phone_number',
            'email', 'date_of_birth', 'nationality'
        ]

        for field in required_fields:
            if field not in data or not data.get(field):
                errors.append(f"{field.replace('_', ' ').title()} is required")

        # Validate individual fields
        if 'full_name' in data and data['full_name']:
            if len(data['full_name'].strip()) < 3:
                errors.append("Full name must be at least 3 characters")

        if 'license_number' in data and data['license_number']:
            if not re.match(TransportValidators.LICENSE_REGEX, data['license_number']):
                errors.append("Invalid license number format")

        if 'phone_number' in data and data['phone_number']:
            is_valid, phone_error = TransportValidators.validate_phone(
                data['phone_number']
            )
            if not is_valid:
                errors.append(phone_error)

        if 'email' in data and data['email']:
            is_valid, email_error = TransportValidators.validate_email(
                data['email']
            )
            if not is_valid:
                errors.append(email_error)

        if 'date_of_birth' in data and data['date_of_birth']:
            is_valid, dob_error = TransportValidators.validate_date_of_birth(
                data['date_of_birth']
            )
            if not is_valid:
                errors.append(dob_error)

        if 'nationality' in data and data['nationality']:
            if data['nationality'] not in TransportValidators.AFCON_COUNTRIES:
                errors.append(f"Nationality must be an AFCON country code")

        # Optional fields validation
        if 'emergency_contact' in data and data['emergency_contact']:
            is_valid, ec_error = TransportValidators.validate_phone(
                data['emergency_contact']
            )
            if not is_valid:
                errors.append(f"Emergency contact: {ec_error}")

        if 'years_of_experience' in data and data['years_of_experience']:
            try:
                years = int(data['years_of_experience'])
                if years < 0 or years > 50:
                    errors.append("Years of experience must be between 0 and 50")
            except ValueError:
                errors.append("Years of experience must be a valid number")

        return len(errors) == 0, errors

    @staticmethod
    def validate_vehicle_registration(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Validate vehicle registration data.

        Args:
            data: Vehicle registration data

        Returns:
            Tuple of (is_valid, error_messages)
        """
        errors = []

        # Required fields
        required_fields = [
            'plate_number', 'make', 'model', 'year',
            'vehicle_class', 'capacity', 'color'
        ]

        for field in required_fields:
            if field not in data or not data.get(field):
                errors.append(f"{field.replace('_', ' ').title()} is required")

        # Validate individual fields
        if 'plate_number' in data and data['plate_number']:
            if not re.match(TransportValidators.PLATE_REGEX, data['plate_number']):
                errors.append("Invalid license plate format")

        if 'make' in data and data['make']:
            if len(data['make'].strip()) < 2:
                errors.append("Vehicle make must be at least 2 characters")

        if 'model' in data and data['model']:
            if len(data['model'].strip()) < 1:
                errors.append("Vehicle model is required")

        if 'year' in data and data['year']:
            try:
                year = int(data['year'])
                current_year = datetime.now().year
                if year < 1990 or year > current_year + 1:
                    errors.append(f"Vehicle year must be between 1990 and {current_year + 1}")
            except ValueError:
                errors.append("Vehicle year must be a valid number")

        if 'vehicle_class' in data and data['vehicle_class']:
            valid_classes = ['ECONOMY', 'COMFORT', 'PREMIUM', 'LUXURY', 'VAN', 'BUS']
            if data['vehicle_class'].upper() not in valid_classes:
                errors.append(f"Vehicle class must be one of: {', '.join(valid_classes)}")

        if 'capacity' in data and data['capacity']:
            try:
                capacity = int(data['capacity'])
                if capacity < 1 or capacity > 50:
                    errors.append("Vehicle capacity must be between 1 and 50")
            except ValueError:
                errors.append("Vehicle capacity must be a valid number")

        if 'color' in data and data['color']:
            if len(data['color'].strip()) < 3:
                errors.append("Vehicle color must be at least 3 characters")

        # Optional fields validation
        if 'vin' in data and data['vin']:
            if len(data['vin']) != 17:
                errors.append("VIN must be 17 characters")

        if 'insurance_expiry' in data and data['insurance_expiry']:
            is_valid, date_error = TransportValidators.validate_future_date(
                data['insurance_expiry']
            )
            if not is_valid:
                errors.append(f"Insurance expiry: {date_error}")

        if 'registration_expiry' in data and data['registration_expiry']:
            is_valid, date_error = TransportValidators.validate_future_date(
                data['registration_expiry']
            )
            if not is_valid:
                errors.append(f"Registration expiry: {date_error}")

        return len(errors) == 0, errors

    @staticmethod
    def validate_organisation_transport(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Validate organisation transport profile data.

        Args:
            data: Organisation transport data

        Returns:
            Tuple of (is_valid, error_messages)
        """
        errors = []

        # Required fields
        required_fields = [
            'organisation_name', 'registration_number',
            'contact_email', 'phone_number', 'country'
        ]

        for field in required_fields:
            if field not in data or not data.get(field):
                errors.append(f"{field.replace('_', ' ').title()} is required")

        # Validate individual fields
        if 'organisation_name' in data and data['organisation_name']:
            if len(data['organisation_name'].strip()) < 3:
                errors.append("Organisation name must be at least 3 characters")

        if 'registration_number' in data and data['registration_number']:
            if len(data['registration_number'].strip()) < 5:
                errors.append("Registration number must be at least 5 characters")

        if 'contact_email' in data and data['contact_email']:
            is_valid, email_error = TransportValidators.validate_email(
                data['contact_email']
            )
            if not is_valid:
                errors.append(email_error)

        if 'phone_number' in data and data['phone_number']:
            is_valid, phone_error = TransportValidators.validate_phone(
                data['phone_number']
            )
            if not is_valid:
                errors.append(phone_error)

        if 'country' in data and data['country']:
            if data['country'] not in TransportValidators.AFCON_COUNTRIES:
                errors.append(f"Country must be an AFCON country code")

        # Optional fields validation
        if 'vat_number' in data and data['vat_number']:
            if not re.match(TransportValidators.VAT_REGEX, data['vat_number']):
                errors.append("Invalid VAT/TIN format")

        if 'website' in data and data['website']:
            is_valid, url_error = TransportValidators.validate_url(
                data['website']
            )
            if not is_valid:
                errors.append(f"Website: {url_error}")

        if 'fleet_size' in data and data['fleet_size']:
            try:
                fleet_size = int(data['fleet_size'])
                if fleet_size < 1 or fleet_size > 1000:
                    errors.append("Fleet size must be between 1 and 1000")
            except ValueError:
                errors.append("Fleet size must be a valid number")

        return len(errors) == 0, errors

    @staticmethod
    def validate_booking_request(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Validate transport booking request.

        Args:
            data: Booking request data

        Returns:
            Tuple of (is_valid, error_messages)
        """
        errors = []

        required_fields = [
            'pickup_location', 'dropoff_location', 'service_type'
        ]

        for field in required_fields:
            if field not in data or not data.get(field):
                errors.append(f"{field.replace('_', ' ').title()} is required")

        # booking_mode gates pickup_time: instant rides take the
        # server-clock pickup_time from create_booking (no client value
        # required); scheduled rides require an explicit ISO pickup_time.
        _mode = str(data.get('booking_mode') or '').strip().lower()
        if _mode == 'scheduled':
            if 'pickup_time' not in data or not data.get('pickup_time'):
                errors.append("Pickup Time is required")

        # Validate coordinates if provided
        if 'pickup_lat' in data and 'pickup_lng' in data:
            if not TransportValidators.validate_coordinates(
                    data['pickup_lat'], data['pickup_lng']
            ):
                errors.append("Invalid pickup coordinates")

        if 'dropoff_lat' in data and 'dropoff_lng' in data:
            if not TransportValidators.validate_coordinates(
                    data['dropoff_lat'], data['dropoff_lng']
            ):
                errors.append("Invalid dropoff coordinates")

        # Validate passenger count
        if 'passenger_count' in data:
            try:
                count = int(data['passenger_count'])
                if count < 1 or count > 100:
                    errors.append("Passenger count must be between 1 and 100")
            except ValueError:
                errors.append("Passenger count must be a valid number")

        # Validate service type (canonical ServiceType enum values)
        valid_service_types = [
            'airport_arrival', 'airport_departure', 'stadium_shuttle',
            'hotel_transfer', 'city_tour', 'on_demand',
            'scheduled_route', 'custom_tour'
        ]
        if 'service_type' in data and data['service_type']:
            st = data['service_type'].lower()
            if st not in valid_service_types:
                errors.append(f"Service type must be one of: {', '.join(valid_service_types)}")

        # Validate vehicle class (canonical VehicleClass enum values)
        valid_classes = ['economy', 'comfort', 'premium', 'luxury', 'van', 'bus']
        vehicle_class_key = 'vehicle_class' if data.get('vehicle_class') else 'preferred_vehicle_class'
        if vehicle_class_key in data and data[vehicle_class_key]:
            vc = data[vehicle_class_key].lower()
            if vc not in valid_classes:
                errors.append(f"Vehicle class must be one of: {', '.join(valid_classes)}")

        # Validate scheduled/pickup time if provided
        if 'scheduled_time' in data and data['scheduled_time']:
            is_valid, time_error = TransportValidators.validate_future_datetime(
                data['scheduled_time']
            )
            if time_error:
                errors.append(f"Scheduled time: {time_error}")
        elif 'pickup_time' in data and data.get('pickup_time'):
            try:
                datetime.fromisoformat(str(data['pickup_time']))
            except ValueError:
                errors.append("Pickup time must be a valid datetime")

        # Validate special requirements
        if 'special_requirements' in data and data['special_requirements']:
            if len(data['special_requirements']) > 500:
                errors.append("Special requirements cannot exceed 500 characters")

        return len(errors) == 0, errors

    @staticmethod
    def validate_payment(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Validate payment data.

        Args:
            data: Payment data

        Returns:
            Tuple of (is_valid, error_messages)
        """
        errors = []

        # Required fields
        required_fields = ['amount', 'currency', 'payment_method']

        for field in required_fields:
            if field not in data or not data.get(field):
                errors.append(f"{field.replace('_', ' ').title()} is required")

        # Validate amount
        if 'amount' in data and data['amount']:
            try:
                amount = Decimal(str(data['amount']))
                if amount <= 0:
                    errors.append("Amount must be greater than 0")
                if amount > Decimal('1000000'):  # 1 million limit
                    errors.append("Amount cannot exceed 1,000,000")
            except (InvalidOperation, ValueError):
                errors.append("Amount must be a valid number")

        # Validate currency from AFCON360's canonical currency enum, while
        # retaining the existing validator's legacy EGP allowance. This keeps
        # payment validation aligned with transport booking/wallet currency
        # support (notably UGX) instead of rejecting a valid Ugandan fare.
        from app.utils.enums import Currency as CanonicalCurrency
        valid_currencies = sorted(
            set(CanonicalCurrency.values()) | {'XAF', 'XOF', 'EGP'}
        )
        if 'currency' in data and data['currency']:
            if data['currency'].upper() not in valid_currencies:
                errors.append(f"Currency must be one of: {', '.join(valid_currencies)}")

        # Validate payment method
        valid_methods = ['CASH', 'CARD', 'MOBILE_MONEY', 'WALLET', 'VOUCHER']
        if 'payment_method' in data and data['payment_method']:
            if data['payment_method'].upper() not in valid_methods:
                errors.append(f"Payment method must be one of: {', '.join(valid_methods)}")

        return len(errors) == 0, errors

    @staticmethod
    def validate_rating(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Validate rating data.

        Args:
            data: Rating data

        Returns:
            Tuple of (is_valid, error_messages)
        """
        errors = []

        # Required fields
        required_fields = ['rating', 'booking_id']

        for field in required_fields:
            if field not in data or not data.get(field):
                errors.append(f"{field.replace('_', ' ').title()} is required")

        # Validate rating value
        if 'rating' in data and data['rating']:
            try:
                rating = float(data['rating'])
                if rating < 1 or rating > 5:
                    errors.append("Rating must be between 1 and 5")
            except ValueError:
                errors.append("Rating must be a valid number")

        # Validate comment length
        if 'comment' in data and data['comment']:
            if len(data['comment']) > 500:
                errors.append("Comment cannot exceed 500 characters")

        return len(errors) == 0, errors

    @staticmethod
    def validate_phone(phone_number: str) -> Tuple[bool, str]:
        """
        Validate phone number format.

        Args:
            phone_number: Phone number to validate

        Returns:
            Tuple of (is_valid, error_message)
        """
        if not phone_number:
            return False, "Phone number is required"

        # Clean phone number
        phone = re.sub(r'[^\d+]', '', phone_number)

        # Check E.164 format
        if not re.match(TransportValidators.PHONE_REGEX, phone):
            return False, "Invalid phone number format. Use international format (e.g., +1234567890)"

        # Try to parse with phonenumbers if available
        if PHONENUMBERS_AVAILABLE and phonenumbers:
            try:
                parsed = phonenumbers.parse(phone)
                if not phonenumbers.is_valid_number(parsed):
                    return False, "Invalid phone number"
            except Exception as e:
                # Fallback to basic validation
                if len(phone) < 10 or len(phone) > 15:
                    return False, "Phone number must be 10-15 digits"
        else:
            # Basic validation without phonenumbers
            if len(phone) < 10 or len(phone) > 15:
                return False, "Phone number must be 10-15 digits"

        return True, ""

    @staticmethod
    def validate_email(email: str) -> Tuple[bool, str]:
        """
        Validate email address.

        Args:
            email: Email address to validate

        Returns:
            Tuple of (is_valid, error_message)
        """
        if not email:
            return False, "Email is required"

        if EMAIL_VALIDATOR_AVAILABLE and validate_email:
            try:
                # Validate email format
                valid = validate_email(email)
                # Normalize email
                normalized_email = valid.email
                return True, ""
            except EmailNotValidError as e:
                return False, str(e)
        else:
            # Fallback to regex validation
            email_regex = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
            if re.match(email_regex, email):
                return True, ""
            else:
                return False, "Invalid email format"

    @staticmethod
    def validate_url(url: str) -> Tuple[bool, str]:
        """
        Validate URL format.

        Args:
            url: URL to validate

        Returns:
            Tuple of (is_valid, error_message)
        """
        if not url:
            return True, ""  # URL is optional

        url_pattern = re.compile(
            r'^https?://'  # http:// or https://
            r'(?:(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+[A-Z]{2,6}\.?|'  # domain...
            r'localhost|'  # localhost...
            r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})'  # ...or ip
            r'(?::\d+)?'  # optional port
            r'(?:/?|[/?]\S+)$', re.IGNORECASE)

        if not url_pattern.match(url):
            return False, "Invalid URL format"

        return True, ""

    @staticmethod
    def validate_date_of_birth(dob: str) -> Tuple[bool, str]:
        """
        Validate date of birth (must be at least 18 years old).

        Args:
            dob: Date of birth string (YYYY-MM-DD)

        Returns:
            Tuple of (is_valid, error_message)
        """
        try:
            birth_date = datetime.strptime(dob, '%Y-%m-%d').date()
            today = date.today()
            age = today.year - birth_date.year - (
                    (today.month, today.day) < (birth_date.month, birth_date.day)
            )

            if age < 18:
                return False, "Must be at least 18 years old"
            if age > 100:
                return False, "Invalid date of birth"

            return True, ""
        except ValueError:
            return False, "Invalid date format. Use YYYY-MM-DD"

    @staticmethod
    def validate_future_date(date_str: str) -> Tuple[bool, str]:
        """
        Validate that date is in the future.

        Args:
            date_str: Date string (YYYY-MM-DD)

        Returns:
            Tuple of (is_valid, error_message)
        """
        try:
            check_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            today = date.today()

            if check_date < today:
                return False, "Date must be in the future"

            return True, ""
        except ValueError:
            return False, "Invalid date format. Use YYYY-MM-DD"

    @staticmethod
    def validate_future_datetime(datetime_str: str) -> Tuple[bool, str]:
        """
        Validate that datetime is in the future.

        Args:
            datetime_str: Datetime string (ISO format)

        Returns:
            Tuple of (is_valid, error_message)
        """
        try:
            check_datetime = datetime.fromisoformat(datetime_str.replace('Z', '+00:00'))
            now = datetime.now(check_datetime.tzinfo) if check_datetime.tzinfo else datetime.now()

            # Allow 5 minutes buffer for scheduling
            buffer = timedelta(minutes=5)
            if check_datetime < (now - buffer):
                return False, "Datetime must be in the future"

            # Don't allow too far in the future (1 year max)
            max_future = timedelta(days=365)
            if check_datetime > (now + max_future):
                return False, "Datetime cannot be more than 1 year in the future"

            return True, ""
        except ValueError:
            return False, "Invalid datetime format. Use ISO format (YYYY-MM-DDTHH:MM:SS)"

    @staticmethod
    def validate_coordinates(lat: Any, lng: Any) -> bool:
        """
        Validate latitude and longitude coordinates.

        Args:
            lat: Latitude
            lng: Longitude

        Returns:
            Boolean indicating if coordinates are valid
        """
        # UI-LOC-02A: bool is a subclass of int — float(True) == 1.0 would
        # otherwise launder True/False into valid coordinates. Raw bool
        # input is never a coordinate.
        if isinstance(lat, bool) or isinstance(lng, bool):
            return False
        try:
            latitude = float(lat)
            longitude = float(lng)

            # Validate ranges
            if not (-90 <= latitude <= 90):
                return False
            if not (-180 <= longitude <= 180):
                return False

            # Validate format
            lat_str = format(latitude, "f").rstrip("0").rstrip(".")
            lng_str = format(longitude, "f").rstrip("0").rstrip(".")

            if not re.match(TransportValidators.COORDINATE_REGEX, lat_str):
                return False
            if not re.match(TransportValidators.COORDINATE_REGEX, lng_str):
                return False

            return True
        except (ValueError, TypeError):
            return False

    @staticmethod
    def validate_json(data: str) -> Tuple[bool, str]:
        """
        Validate JSON string.

        Args:
            data: JSON string to validate

        Returns:
            Tuple of (is_valid, error_message)
        """
        try:
            json.loads(data)
            return True, ""
        except json.JSONDecodeError as e:
            return False, f"Invalid JSON: {str(e)}"

    @staticmethod
    def validate_numeric_range(value: Any, min_val: float, max_val: float) -> Tuple[bool, str]:
        """
        Validate numeric value is within range.

        Args:
            value: Value to validate
            min_val: Minimum allowed value
            max_val: Maximum allowed value

        Returns:
            Tuple of (is_valid, error_message)
        """
        try:
            num = float(value)
            if min_val <= num <= max_val:
                return True, ""
            else:
                return False, f"Value must be between {min_val} and {max_val}"
        except (ValueError, TypeError):
            return False, "Value must be a valid number"


# Convenience functions
def validate_driver_registration(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Convenience wrapper for driver registration validation"""
    return TransportValidators.validate_driver_registration(data)


def validate_vehicle_registration(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Convenience wrapper for vehicle registration validation"""
    return TransportValidators.validate_vehicle_registration(data)


def validate_organisation_transport(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Convenience wrapper for organisation transport validation"""
    return TransportValidators.validate_organisation_transport(data)


def validate_booking_request(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Convenience wrapper for booking request validation"""
    return TransportValidators.validate_booking_request(data)


def validate_payment(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Convenience wrapper for payment validation"""
    return TransportValidators.validate_payment(data)


def validate_rating(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Convenience wrapper for rating validation"""
    return TransportValidators.validate_rating(data)


# ---------------------------------------------------------------------------
# Country name → ISO 3166-1 alpha-2 lookup (AFCON360 target markets)
# ---------------------------------------------------------------------------

COUNTRY_NAME_TO_CODE: Dict[str, str] = {
    # --- East Africa ---
    "uganda": "UG", "kenya": "KE", "tanzania": "TZ", "rwanda": "RW",
    "burundi": "BI", "south sudan": "SS", "ethiopia": "ET", "somalia": "SO",
    "djibouti": "DJ", "eritrea": "ER", "madagascar": "MG", "mauritius": "MU",
    "comoros": "KM", "seychelles": "SC",
    # --- West Africa ---
    "nigeria": "NG", "ghana": "GH", "senegal": "SN", "ivory coast": "CI",
    "cote d'ivoire": "CI", "mali": "ML", "burkina faso": "BF",
    "guinea": "GN", "guinea-bissau": "GW", "sierra leone": "SL",
    "liberia": "LR", "gambia": "GM", "cape verde": "CV",
    "togo": "TG", "benin": "BJ", "niger": "NE", "nigeria": "NG",
    # --- Central Africa ---
    "cameroon": "CM", "congo": "CG", "republic of congo": "CG",
    "dr congo": "CD", "democratic republic of congo": "CD",
    "democratic republic of the congo": "CD", "central african republic": "CF",
    "chad": "TD", "gabon": "GA", "equatorial guinea": "GQ",
    "sao tome and principe": "ST",
    # --- North Africa ---
    "egypt": "EG", "morocco": "MA", "algeria": "DZ", "tunisia": "TN",
    "libya": "LY", "sudan": "SD",
    # --- Southern Africa ---
    "south africa": "ZA", "zimbabwe": "ZW", "zambia": "ZM",
    "mozambique": "MZ", "malawi": "MW", "angola": "AO",
    "namibia": "NA", "botswana": "BW", "lesotho": "LS",
    "eswatini": "SZ", "swaziland": "SZ", "mauritania": "MR",
    # --- International ---
    "united states": "US", "usa": "US", "united kingdom": "GB",
    "great britain": "GB", "england": "GB", "canada": "CA",
    "australia": "AU", "india": "IN", "china": "CN", "japan": "JP",
    "germany": "DE", "france": "FR", "spain": "ES", "italy": "IT",
    "brazil": "BR", "mexico": "MX", "united arab emirates": "AE",
    "uae": "AE", "saudi arabia": "SA", "qatar": "QA",
    "netherlands": "NL", "belgium": "BE", "portugal": "PT",
    "sweden": "SE", "norway": "NO", "denmark": "DK", "switzerland": "CH",
    "austria": "AT", "ireland": "IE",
}


def resolve_country_code(raw: Optional[str]) -> Optional[str]:
    """Resolve a user-supplied country string to an ISO 3166-1 alpha-2 code.

    Accepts:
      * a 2-letter uppercase code (``UG``) — returned as-is
      * a full country name (``Uganda``) — looked up case-insensitively

    Returns ``None`` when the input cannot be resolved.
    """
    if not raw:
        return None
    code = raw.strip()
    # Already a valid 2-letter alpha code
    if len(code) == 2 and code.isalpha() and code.isupper():
        return code
    # Try lowercase name lookup
    name = code.lower()
    return COUNTRY_NAME_TO_CODE.get(name)
