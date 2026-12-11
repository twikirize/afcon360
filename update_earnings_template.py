with open(r'C:\Users\OBED\Desktop\afcon360_app\templates\transport\driver\driver_dashboard.html', 'r') as f:
    content = f.read()

# Find and replace the EARNINGS section
old_earnings = '''{# ============================ EARNINGS ============================ #}
<section class="ck-panel" data-panel="earnings" aria-label="Earnings and performance">
  <div class="ck-col">
    <div class="card ws-card">
      <div class="card-header"><span class="card-title"><i class="fa-solid fa-sack-dollar"></i> Total captured earnings</span></div>
      <div style="padding:20px 16px;">
        <div style="font-family:var(--font-display);font-size:1.7rem;font-weight:800;color:var(--green);">
          UGX {{ '%.0f'|format(earnings|float) if earnings else '0' }}
        </div>
        <div style="font-size:0.76rem;color:var(--text-muted);margin-top:2px;">
          Sum of your completed, captured trips on this driver profile.
        </div>
      </div>
    </div>
    <div style="font-size:0.74rem;color:var(--text-muted);line-height:1.5;padding:0 4px;">
      Detailed payout schedules and period reports are managed by the AFCON360 finance team. Dashboard totals reflect trips captured on your driver profile.
    </div>
  </div>

  <div class="ck-col">
    <div class="card ws-card">
      <div class="card-header"><span class="card-title"><i class="fa-solid fa-chart-line"></i> Performance</span></div>
      <div class="ws-row"><span class="ws-k">Reliability score</span><span class="ws-v">{{ driver_profile.reliability_score|default(0) }}/100</span></div>
      <div class="ws-row"><span class="ws-k">Safety score</span><span class="ws-v">{{ driver_profile.safety_score|default(0) }}/100</span></div>
      <div class="ws-row"><span class="ws-k">Acceptance rate</span><span class="ws-v">{{ '%.1f'|format(driver_profile.acceptance_rate|float) if driver_profile.acceptance_rate is not none else '0.0' }}%</span></div>
      <div class="ws-row"><span class="ws-k">Cancellation rate</span><span class="ws-v">{{ '%.1f'|format(driver_profile.cancellation_rate|float) if driver_profile.cancellation_rate is not none else '0.0' }}%</span></div>
      <div class="ws-row"><span class="ws-k">Total distance</span><span class="ws-v">{{ driver_profile.total_distance_km|default(0) }} km</span></div>
      <div class="ws-row"><span class="ws-k">Total duration</span><span class="ws-v">{{ driver_profile.total_duration_minutes|default(0) }} min</span></div>
      <div class="ws-row" style="border-bottom:none;"><span class="ws-k">Total ratings</span><span class="ws-v">{{ driver_profile.total_ratings|default(0) }}</span></div>
    </div>
  </div>
</section>'''

new_earnings = '''{# ============================ EARNINGS ============================ #}
<section class="ck-panel" data-panel="earnings" aria-label="Earnings and performance">
  <style nonce="{{ csp_nonce }}">
    .earnings-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      flex-wrap: wrap;
      margin-bottom: 20px;
      padding: 0 4px;
    }
    .earnings-title {
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .earnings-title i {
      font-size: 1.3rem;
      color: var(--green);
    }
    .earnings-title h2 {
      margin: 0;
      font-size: 1.1rem;
      font-weight: 700;
      color: var(--text);
    }
    .earnings-subtitle {
      margin: 2px 0 0;
      font-size: 0.76rem;
      color: var(--text-muted);
    }
    .period-selector {
      display: flex;
      gap: 6px;
      background: var(--bg-surface-alt);
      padding: 4px;
      border-radius: 10px;
      border: 1px solid var(--border);
    }
    .period-btn {
      display: flex;
      align-items: center;
      gap: 6px;
      padding: 8px 14px;
      border: none;
      background: transparent;
      color: var(--text-muted);
      font-size: 0.76rem;
      font-weight: 600;
      border-radius: 8px;
      cursor: pointer;
      transition: all 0.2s ease;
      white-space: nowrap;
    }
    .period-btn:hover {
      color: var(--text);
      background: rgba(255,255,255,0.5);
    }
    .period-btn.active {
      background: var(--green);
      color: white;
      box-shadow: 0 2px 8px rgba(34, 197, 94, 0.3);
    }
    .period-btn i {
      font-size: 0.85rem;
    }

    .earnings-summary {
      background: linear-gradient(135deg, var(--green) 0%, #059669 100%);
      border-radius: 16px;
      padding: 24px;
      margin-bottom: 20px;
      position: relative;
      overflow: hidden;
    }
    .earnings-summary::before {
      content: '';
      position: absolute;
      top: -50%;
      right: -50%;
      width: 100%;
      height: 200%;
      background: radial-gradient(circle, rgba(255,255,255,0.1) 0%, transparent 70%);
      pointer-events: none;
    }
    .earnings-main {
      position: relative;
      z-index: 1;
      display: flex;
      align-items: baseline;
      gap: 12px;
      flex-wrap: wrap;
    }
    .earnings-main-amount {
      font-family: var(--font-display);
      font-size: clamp(2.2rem, 5vw, 3.5rem);
      font-weight: 800;
      color: white;
      line-height: 1;
    }
    .earnings-main-currency {
      font-size: 1.1rem;
      font-weight: 600;
      color: rgba(255,255,255,0.9);
      margin-bottom: 2px;
    }
    .earnings-main-period {
      font-size: 0.85rem;
      color: rgba(255,255,255,0.8);
      font-weight: 500;
    }
    .earnings-change {
      display: flex;
      align-items: center;
      gap: 6px;
      margin-left: auto;
      padding: 8px 14px;
      background: rgba(255,255,255,0.15);
      border-radius: 10px;
      backdrop-filter: blur(10px);
    }
    .earnings-change.positive { color: #86efac; }
    .earnings-change.negative { color: #fca5a5; }
    .earnings-change i { font-size: 0.9rem; }
    .earnings-change-value { font-weight: 700; font-size: 0.85rem; }
    .earnings-change-label { font-size: 0.7rem; opacity: 0.8; }

    .earnings-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
      gap: 14px;
      margin-bottom: 24px;
    }
    .earning-card {
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 20px 16px;
      position: relative;
      transition: all 0.2s ease;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .earning-card:hover {
      transform: translateY(-2px);
      box-shadow: 0 8px 24px rgba(0,0,0,0.08);
      border-color: var(--green);
    }
    .earning-card.today { border-top: 3px solid var(--blue); }
    .earning-card.week { border-top: 3px solid var(--purple); }
    .earning-card.month { border-top: 3px solid var(--amber); }
    .earning-card.year { border-top: 3px solid var(--indigo); }
    .earning-card.total { border-top: 3px solid var(--green); }
    .earning-card-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .earning-card-label {
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 0.7rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--text-muted);
    }
    .earning-card-label i {
      font-size: 1rem;
    }
    .earning-card.today .earning-card-label i { color: var(--blue); }
    .earning-card.week .earning-card-label i { color: var(--purple); }
    .earning-card.month .earning-card-label i { color: var(--amber); }
    .earning-card.year .earning-card-label i { color: var(--indigo); }
    .earning-card.total .earning-card-label i { color: var(--green); }
    .earning-card-amount {
      font-family: var(--font-display);
      font-size: 1.5rem;
      font-weight: 800;
      color: var(--text);
      line-height: 1.2;
    }
    .earning-card-total .earning-card-amount { color: var(--green); }
    .earning-card-sub {
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 0.68rem;
      color: var(--text-muted);
    }
    .earning-card-trips {
      display: flex;
      align-items: center;
      gap: 4px;
    }
    .earning-card-trips i { font-size: 0.7rem; }
    .earning-card-avg {
      font-family: var(--font-mono);
      font-size: 0.7rem;
    }

    .earnings-breakdown {
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      overflow: hidden;
      margin-bottom: 20px;
    }
    .breakdown-header {
      display: grid;
      grid-template-columns: 1fr 80px 80px 100px;
      gap: 12px;
      padding: 12px 16px;
      background: var(--bg-surface-alt);
      border-bottom: 1px solid var(--border);
      font-size: 0.62rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--text-muted);
    }
    .breakdown-row {
      display: grid;
      grid-template-columns: 1fr 80px 80px 100px;
      gap: 12px;
      padding: 14px 16px;
      border-bottom: 1px solid var(--border);
      transition: background 0.15s;
      align-items: center;
    }
    .breakdown-row:last-child { border-bottom: none; }
    .breakdown-row:hover { background: var(--bg-surface-alt); }
    .breakdown-period {
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .breakdown-period-icon {
      width: 32px;
      height: 32px;
      border-radius: 8px;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 0.85rem;
      flex-shrink: 0;
    }
    .breakdown-row.today .breakdown-period-icon { background: rgba(59,130,246,0.15); color: var(--blue); }
    .breakdown-row.week .breakdown-period-icon { background: rgba(168,85,247,0.15); color: var(--purple); }
    .breakdown-row.month .breakdown-period-icon { background: rgba(245,158,11,0.15); color: var(--amber); }
    .breakdown-row.year .breakdown-period-icon { background: rgba(99,102,241,0.15); color: var(--indigo); }
    .breakdown-row.total .breakdown-period-icon { background: rgba(34,197,94,0.15); color: var(--green); }
    .breakdown-period-name { font-weight: 600; font-size: 0.82rem; color: var(--text); }
    .breakdown-period-date { font-size: 0.65rem; color: var(--text-muted); }
    .breakdown-trips { font-family: var(--font-mono); font-size: 0.8rem; color: var(--text); }
    .breakdown-amount { font-family: var(--font-display); font-size: 0.95rem; font-weight: 700; color: var(--green); }
    .breakdown-avg { font-family: var(--font-mono); font-size: 0.7rem; color: var(--text-muted); }

    .performance-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 12px;
    }
    .perf-card {
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px;
      display: flex;
      flex-direction: column;
      gap: 6px;
      transition: all 0.2s;
    }
    .perf-card:hover { border-color: var(--green); transform: translateY(-1px); }
    .perf-card-header {
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 0.62rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: var(--text-muted);
    }
    .perf-card-header i { font-size: 0.9rem; color: var(--green); }
    .perf-card-value {
      font-family: var(--font-display);
      font-size: 1.35rem;
      font-weight: 800;
      color: var(--text);
    }
    .perf-card-sub { font-size: 0.68rem; color: var(--text-muted); }

    @media (max-width: 768px) {
      .breakdown-header { display: none; }
      .breakdown-row {
        grid-template-columns: 1fr;
        gap: 8px;
        padding: 14px 16px;
      }
      .breakdown-period { justify-content: space-between; }
      .breakdown-period-date { order: -1; }
      .breakdown-amount { font-size: 1.1rem; }
      .earnings-grid { grid-template-columns: repeat(2, 1fr); }
      .earning-card-amount { font-size: 1.25rem; }
      .period-btn { padding: 6px 10px; font-size: 0.7rem; }
      .period-btn i { display: none; }
      .earnings-main-amount { font-size: 2rem; }
    }
    @media (max-width: 480px) {
      .earnings-grid { grid-template-columns: 1fr; }
    }
  </style>

  {# Earnings Overview #}
  <div class="card ws-card">
    <div class="card-header">
      <div class="earnings-title">
        <i class="fa-solid fa-sack-dollar"></i>
        <div>
          <h2>Earnings Overview</h2>
          <div class="earnings-subtitle">Track your earnings across different time periods</div>
        </div>
      </div>
      <div class="period-selector" role="tablist" aria-label="Earnings period">
        <button type="button" class="period-btn active" data-period="today" role="tab" aria-selected="true"><i class="fa-solid fa-sun"></i> Today</button>
        <button type="button" class="period-btn" data-period="week" role="tab" aria-selected="false"><i class="fa-solid fa-calendar-week"></i> This Week</button>
        <button type="button" class="period-btn" data-period="month" role="tab" aria-selected="false"><i class="fa-solid fa-calendar-days"></i> This Month</button>
        <button type="button" class="period-btn" data-period="year" role="tab" aria-selected="false"><i class="fa-solid fa-calendar"></i> This Year</button>
        <button type="button" class="period-btn" data-period="total" role="tab" aria-selected="false"><i class="fa-solid fa-infinity"></i> All Time</button>
      </div>
    </div>

    <div class="earnings-summary" id="earningsSummary">
      <div class="earnings-main">
        <div>
          <div class="earnings-main-currency">UGX</div>
          <div class="earnings-main-amount" id="earningsMainAmount">0</div>
        </div>
        <div class="earnings-main-period" id="earningsMainPeriod">Today</div>
        <div class="earnings-change positive" id="earningsChange" style="display:none;">
          <i class="fa-solid fa-arrow-up"></i>
          <span class="earnings-change-value" id="earningsChangeValue">0%</span>
          <span class="earnings-change-label" id="earningsChangeLabel">vs last period</span>
        </div>
      </div>
    </div>

    {# Earnings Cards Grid #}
    <div class="earnings-grid" id="earningsGrid">
      <div class="earning-card today" data-period="today">
        <div class="earning-card-header">
          <span class="earning-card-label"><i class="fa-solid fa-sun"></i> Today</span>
        </div>
        <div class="earning-card-amount" data-value="{{ earnings_breakdown.today|default(0) }}">UGX 0</div>
        <div class="earning-card-sub">
          <span class="earning-card-trips"><i class="fa-solid fa-route"></i> <span id="todayTrips">0</span> trips</span>
          <span class="earning-card-avg" id="todayAvg">Avg: UGX 0</span>
        </div>
      </div>
      <div class="earning-card week" data-period="week">
        <div class="earning-card-header">
          <span class="earning-card-label"><i class="fa-solid fa-calendar-week"></i> This Week</span>
        </div>
        <div class="earning-card-amount" data-value="{{ earnings_breakdown.week|default(0) }}">UGX 0</div>
        <div class="earning-card-sub">
          <span class="earning-card-trips"><i class="fa-solid fa-route"></i> <span id="weekTrips">0</span> trips</span>
          <span class="earning-card-avg" id="weekAvg">Avg: UGX 0</span>
        </div>
      </div>
      <div class="earning-card month" data-period="month">
        <div class="earning-card-header">
          <span class="earning-card-label"><i class="fa-solid fa-calendar-days"></i> This Month</span>
        </div>
        <div class="earning-card-amount" data-value="{{ earnings_breakdown.month|default(0) }}">UGX 0</div>
        <div class="earning-card-sub">
          <span class="earning-card-trips"><i class="fa-solid fa-route"></i> <span id="monthTrips">0</span> trips</span>
          <span class="earning-card-avg" id="monthAvg">Avg: UGX 0</span>
        </div>
      </div>
      <div class="earning-card year" data-period="year">
        <div class="earning-card-header">
          <span class="earning-card-label"><i class="fa-solid fa-calendar"></i> This Year</span>
        </div>
        <div class="earning-card-amount" data-value="{{ earnings_breakdown.year|default(0) }}">UGX 0</div>
        <div class="earning-card-sub">
          <span class="earning-card-trips"><i class="fa-solid fa-route"></i> <span id="yearTrips">0</span> trips</span>
          <span class="earning-card-avg" id="yearAvg">Avg: UGX 0</span>
        </div>
      </div>
      <div class="earning-card total" data-period="total">
        <div class="earning-card-header">
          <span class="earning-card-label"><i class="fa-solid fa-infinity"></i> All Time</span>
        </div>
        <div class="earning-card-amount earning-card-total" data-value="{{ earnings_breakdown.total|default(0) }}">UGX 0</div>
        <div class="earning-card-sub">
          <span class="earning-card-trips"><i class="fa-solid fa-route"></i> <span id="totalTrips">0</span> trips</span>
          <span class="earning-card-avg" id="totalAvg">Avg: UGX 0</span>
        </div>
      </div>
    </div>

    {# Detailed Breakdown Table #}
    <div class="earnings-breakdown">
      <div class="breakdown-header">
        <span>Period</span>
        <span>Trips</span>
        <span>Avg/Trip</span>
        <span>Earnings</span>
      </div>
      <div class="breakdown-row today" data-period="today">
        <div class="breakdown-period">
          <div class="breakdown-period-icon"><i class="fa-solid fa-sun"></i></div>
          <div>
            <div class="breakdown-period-name">Today</div>
            <div class="breakdown-period-date" id="todayDate">{{ (earnings_breakdown.today_date if earnings_breakdown.today_date is defined else '') or 'Today' }}</div>
          </div>
        </div>
        <div class="breakdown-trips" id="todayTripsDetail">0</div>
        <div class="breakdown-avg" id="todayAvgDetail">UGX 0</div>
        <div class="breakdown-amount" id="todayAmountDetail">UGX {{ '%.0f'|format(earnings_breakdown.today|default(0)) }}</div>
      </div>
      <div class="breakdown-row week" data-period="week">
        <div class="breakdown-period">
          <div class="breakdown-period-icon"><i class="fa-solid fa-calendar-week"></i></div>
          <div>
            <div class="breakdown-period-name">This Week</div>
            <div class="breakdown-period-date" id="weekDate">Mon - Sun</div>
          </div>
        </div>
        <div class="breakdown-trips" id="weekTripsDetail">0</div>
        <div class="breakdown-avg" id="weekAvgDetail">UGX 0</div>
        <div class="breakdown-amount" id="weekAmountDetail">UGX {{ '%.0f'|format(earnings_breakdown.week|default(0)) }}</div>
      </div>
      <div class="breakdown-row month" data-period="month">
        <div class="breakdown-period">
          <div class="breakdown-period-icon"><i class="fa-solid fa-calendar-days"></i></div>
          <div>
            <div class="breakdown-period-name">This Month</div>
            <div class="breakdown-period-date" id="monthDate">{{ (earnings_breakdown.month_name if earnings_breakdown.month_name is defined else '') or 'Current Month' }}</div>
          </div>
        </div>
        <div class="breakdown-trips" id="monthTripsDetail">0</div>
        <div class="breakdown-avg" id="monthAvgDetail">UGX 0</div>
        <div class="breakdown-amount" id="monthAmountDetail">UGX {{ '%.0f'|format(earnings_breakdown.month|default(0)) }}</div>
      </div>
      <div class="breakdown-row year" data-period="year">
        <div class="breakdown-period">
          <div class="breakdown-period-icon"><i class="fa-solid fa-calendar"></i></div>
          <div>
            <div class="breakdown-period-name">This Year</div>
            <div class="breakdown-period-date" id="yearDate">{{ (earnings_breakdown.year_number if earnings_breakdown.year_number is defined else '') or 'Current Year' }}</div>
          </div>
        </div>
        <div class="breakdown-trips" id="yearTripsDetail">0</div>
        <div class="breakdown-avg" id="yearAvgDetail">UGX 0</div>
        <div class="breakdown-amount" id="yearAmountDetail">UGX {{ '%.0f'|format(earnings_breakdown.year|default(0)) }}</div>
      </div>
      <div class="breakdown-row total" data-period="total">
        <div class="breakdown-period">
          <div class="breakdown-period-icon"><i class="fa-solid fa-infinity"></i></div>
          <div>
            <div class="breakdown-period-name">All Time</div>
            <div class="breakdown-period-date">Since joining</div>
          </div>
        </div>
        <div class="breakdown-trips" id="totalTripsDetail">0</div>
        <div class="breakdown-avg" id="totalAvgDetail">UGX 0</div>
        <div class="breakdown-amount" id="totalAmountDetail">UGX {{ '%.0f'|format(earnings_breakdown.total|default(0)) }}</div>
      </div>
    </div>

    <div style="font-size:0.72rem;color:var(--text-muted);line-height:1.5;padding:4px 0;">
      <i class="fa-solid fa-circle-info"></i> Earnings shown are net amounts after platform commission. Trip counts reflect completed trips with captured payments only.
    </div>
  </div>

  {# Performance Metrics #}
  <div class="card ws-card">
    <div class="card-header"><span class="card-title"><i class="fa-solid fa-chart-line"></i> Performance Metrics</span></div>
    <div class="performance-grid">
      <div class="perf-card">
        <div class="perf-card-header"><i class="fa-solid fa-shield-check"></i> Reliability Score</div>
        <div class="perf-card-value">{{ driver_profile.reliability_score|default(0) }}/100</div>
        <div class="perf-card-sub">Higher = more consistent</div>
      </div>
      <div class="perf-card">
        <div class="perf-card-header"><i class="fa-solid fa-user-shield"></i> Safety Score</div>
        <div class="perf-card-value">{{ driver_profile.safety_score|default(0) }}/100</div>
        <div class="perf-card-sub">Based on incident history</div>
      </div>
      <div class="perf-card">
        <div class="perf-card-header"><i class="fa-solid fa-handshake"></i> Acceptance Rate</div>
        <div class="perf-card-value">{{ '%.1f'|format(driver_profile.acceptance_rate|float) if driver_profile.acceptance_rate is not none else '0.0' }}%</div>
        <div class="perf-card-sub">Offers accepted vs received</div>
      </div>
      <div class="perf-card">
        <div class="perf-card-header"><i class="fa-solid fa-ban"></i> Cancellation Rate</div>
        <div class="perf-card-value">{{ '%.1f'|format(driver_profile.cancellation_rate|float) if driver_profile.cancellation_rate is not none else '0.0' }}%</div>
        <div class="perf-card-sub">Driver-initiated cancellations</div>
      </div>
      <div class="perf-card">
        <div class="perf-card-header"><i class="fa-solid fa-road"></i> Total Distance</div>
        <div class="perf-card-value">{{ driver_profile.total_distance_km|default(0) }} km</div>
        <div class="perf-card-sub">Cumulative completed trips</div>
      </div>
      <div class="perf-card">
        <div class="perf-card-header"><i class="fa-solid fa-clock"></i> Total Duration</div>
        <div class="perf-card-value">{{ driver_profile.total_duration_minutes|default(0) }} min</div>
        <div class="perf-card-sub">Time on completed trips</div>
      </div>
      <div class="perf-card">
        <div class="perf-card-header"><i class="fa-solid fa-star"></i> Total Ratings</div>
        <div class="perf-card-value">{{ driver_profile.total_ratings|default(0) }}</div>
        <div class="perf-card-sub">Average: {{ '%.1f'|format(driver_profile.average_rating|float) if driver_profile.average_rating else '—' }}/5</div>
      </div>
      <div class="perf-card">
        <div class="perf-card-header"><i class="fa-solid fa-calendar-check"></i> Completed Trips</div>
        <div class="perf-card-value">{{ driver_profile.completed_trips|default(0) }}</div>
        <div class="perf-card-sub">Lifetime completed rides</div>
      </div>
    </div>
  </div>
</section>'''

if old_earnings in content:
    content = content.replace(old_earnings, new_earnings)
    with open(r'C:\Users\OBED\Desktop\afcon360_app\templates\transport\driver\driver_dashboard.html', 'w') as f:
        f.write(content)
    print('SUCCESS: Updated earnings panel')
else:
    print('ERROR: Could not find the earnings panel')
    # Let's find what's there
    import re
    match = re.search(r'\{# ============================ EARNINGS ============================ #\}.*?\{# ============================ ASSIGNMENTS ============================ #\}', content, re.DOTALL)
    if match:
        print('Found earnings section, length:', len(match.group(0)))
        print('First 500 chars:', match.group(0)[:500])
    else:
        print('Earnings section not found with regex')
