with open(r'C:\Users\OBED\Desktop\afcon360_app\app\transport\services\booking_service.py', 'r') as f:
    content = f.read()

# Find and replace the get_driver_earnings_breakdown method
old_method = '''    @monitor_endpoint("get_driver_earnings_breakdown")
    def get_driver_earnings_breakdown(self, driver_user_id: int) -> Dict[str, float]:
        """Driver earnings broken down by time period (today, week, month, year, total).

        Applies the driver's commission_rate to each period's gross fares.
        Uses completed_at for period classification since that's when earnings are realized.
        """
        try:
            from app.transport.models import DriverProfile
            import sqlalchemy as sa
            from datetime import datetime, timezone, timedelta
            profile = DriverProfile.query.filter_by(
                user_id=driver_user_id, is_deleted=False
            ).first()
            if not profile:
                return {"today": 0.0, "week": 0.0, "month": 0.0, "year": 0.0, "total": 0.0}

            now = datetime.now(timezone.utc)
            today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            week_start = now - timedelta(days=now.weekday())
            week_start = week_start.replace(hour=0, minute=0, second=0, microsecond=0)
            month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            year_start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)

            # Build base filter for completed + captured bookings
            base_filter = sa.or_(
                Booking.assigned_driver_id == profile.id,
                sa.and_(
                    Booking.booking_metadata.has_key('completed_by_driver_profile_id'),
                    Booking.booking_metadata['completed_by_driver_profile_id'].astext == str(profile.id)
                ),
            )
            status_filter = sa.and_(
                Booking.status == BookingStatusPy.COMPLETED,
                Booking.payment_status == PaymentStatus.CAPTURED,
                Booking.is_deleted == False,  # noqa: E712
            )

            def period_sum(start_dt: datetime) -> float:
                gross = (
                    db.session.query(func.sum(Booking.final_price))
                    .filter(
                        base_filter,
                        status_filter,
                        Booking.completed_at >= start_dt,
                    )
                    .scalar() or 0
                )
                return float(gross)

            today_gross = period_sum(today_start)
            week_gross = period_sum(week_start)
            month_gross = period_sum(month_start)
            year_gross = period_sum(year_start)
            total_gross = (
                db.session.query(func.sum(Booking.final_price))
                .filter(base_filter, status_filter)
                .scalar() or 0
            )
            total_gross = float(total_gross)

            rate = profile.commission_rate
            if rate is None:
                rate_pct = 15.0
            else:
                try:
                    rate_pct = float(rate)
                except (TypeError, ValueError):
                    rate_pct = 15.0
            if rate_pct < 0:
                rate_pct = 0.0
            elif rate_pct > 100:
                rate_pct = 100.0

            net_multiplier = 1.0 - rate_pct / 100.0

            return {
                "today": round(today_gross * net_multiplier, 2),
                "week": round(week_gross * net_multiplier, 2),
                "month": round(month_gross * net_multiplier, 2),
                "year": round(year_gross * net_multiplier, 2),
                "total": round(total_gross * net_multiplier, 2),
            }'''

new_method = '''    @monitor_endpoint("get_driver_earnings_breakdown")
    def get_driver_earnings_breakdown(self, driver_user_id: int) -> Dict[str, Any]:
        """Driver earnings broken down by time period (today, week, month, year, total).

        Applies the driver's commission_rate to each period's gross fares.
        Uses completed_at for period classification since that's when earnings are realized.
        Returns a dict with amounts, trip counts, and date labels for each period.
        """
        try:
            from app.transport.models import DriverProfile
            import sqlalchemy as sa
            from datetime import datetime, timezone, timedelta
            profile = DriverProfile.query.filter_by(
                user_id=driver_user_id, is_deleted=False
            ).first()
            if not profile:
                return {
                    "today": 0.0, "week": 0.0, "month": 0.0, "year": 0.0, "total": 0.0,
                    "today_trips": 0, "week_trips": 0, "month_trips": 0, "year_trips": 0, "total_trips": 0,
                    "today_date": "Today", "week_date": "Mon - Sun", "month_name": "Current Month", "year_number": "Current Year"
                }

            now = datetime.now(timezone.utc)
            today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            week_start = now - timedelta(days=now.weekday())
            week_start = week_start.replace(hour=0, minute=0, second=0, microsecond=0)
            month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            year_start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)

            # Build base filter for completed + captured bookings
            base_filter = sa.or_(
                Booking.assigned_driver_id == profile.id,
                sa.and_(
                    Booking.booking_metadata.has_key('completed_by_driver_profile_id'),
                    Booking.booking_metadata['completed_by_driver_profile_id'].astext == str(profile.id)
                ),
            )
            status_filter = sa.and_(
                Booking.status == BookingStatusPy.COMPLETED,
                Booking.payment_status == PaymentStatus.CAPTURED,
                Booking.is_deleted == False,  # noqa: E712
            )

            def period_sum(start_dt: datetime) -> float:
                gross = (
                    db.session.query(func.sum(Booking.final_price))
                    .filter(
                        base_filter,
                        status_filter,
                        Booking.completed_at >= start_dt,
                    )
                    .scalar() or 0
                )
                return float(gross)

            def period_count(start_dt: datetime) -> int:
                count = (
                    db.session.query(func.count(Booking.id))
                    .filter(
                        base_filter,
                        status_filter,
                        Booking.completed_at >= start_dt,
                    )
                    .scalar() or 0
                )
                return int(count)

            today_gross = period_sum(today_start)
            week_gross = period_sum(week_start)
            month_gross = period_sum(month_start)
            year_gross = period_sum(year_start)
            total_gross = (
                db.session.query(func.sum(Booking.final_price))
                .filter(base_filter, status_filter)
                .scalar() or 0
            )
            total_gross = float(total_gross)

            today_trips = period_count(today_start)
            week_trips = period_count(week_start)
            month_trips = period_count(month_start)
            year_trips = period_count(year_start)
            total_trips = (
                db.session.query(func.count(Booking.id))
                .filter(base_filter, status_filter)
                .scalar() or 0
            )
            total_trips = int(total_trips)

            rate = profile.commission_rate
            if rate is None:
                rate_pct = 15.0
            else:
                try:
                    rate_pct = float(rate)
                except (TypeError, ValueError):
                    rate_pct = 15.0
            if rate_pct < 0:
                rate_pct = 0.0
            elif rate_pct > 100:
                rate_pct = 100.0

            net_multiplier = 1.0 - rate_pct / 100.0

            # Date labels
            today_date = today_start.strftime('%b %d, %Y')
            week_end = week_start + timedelta(days=6)
            week_date = week_start.strftime('%b %d') + ' - ' + week_end.strftime('%b %d, %Y')
            month_name = month_start.strftime('%B %Y')
            year_number = str(year_start.year)

            return {
                "today": round(today_gross * net_multiplier, 2),
                "week": round(week_gross * net_multiplier, 2),
                "month": round(month_gross * net_multiplier, 2),
                "year": round(year_gross * net_multiplier, 2),
                "total": round(total_gross * net_multiplier, 2),
                "today_trips": today_trips,
                "week_trips": week_trips,
                "month_trips": month_trips,
                "year_trips": year_trips,
                "total_trips": total_trips,
                "today_date": today_date,
                "week_date": week_date,
                "month_name": month_name,
                "year_number": year_number
            }'''

if old_method in content:
    content = content.replace(old_method, new_method)
    with open(r'C:\Users\OBED\Desktop\afcon360_app\app\transport\services\booking_service.py', 'w') as f:
        f.write(content)
    print('SUCCESS: Updated get_driver_earnings_breakdown method with trip counts')
else:
    print('ERROR: Could not find the old method')
