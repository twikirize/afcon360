with open(r'C:\Users\OBED\Desktop\afcon360_app\templates\transport\driver\driver_dashboard.html', 'r') as f:
    content = f.read()

# Find the extra_js block and add our earnings JS before the existing scripts
old_js_block = '''{% block extra_js %}
<script nonce="{{ csp_nonce }}">
  // Initialize status pill from existing subsystem indicators'''

new_js_block = '''{% block extra_js %}
<script nonce="{{ csp_nonce }}">
  // Earnings Panel Interactive Logic
  document.addEventListener('DOMContentLoaded', function() {
    // Earnings data from template
    const earningsData = {
      today: { amount: {{ earnings_breakdown.today|default(0) }}, trips: {{ earnings_breakdown.today_trips|default(0) }}, date: '{{ (earnings_breakdown.today_date if earnings_breakdown.today_date is defined else '') or 'Today' }}' },
      week: { amount: {{ earnings_breakdown.week|default(0) }}, trips: {{ earnings_breakdown.week_trips|default(0) }}, date: 'Mon - Sun' },
      month: { amount: {{ earnings_breakdown.month|default(0) }}, trips: {{ earnings_breakdown.month_trips|default(0) }}, date: '{{ (earnings_breakdown.month_name if earnings_breakdown.month_name is defined else '') or 'Current Month' }}' },
      year: { amount: {{ earnings_breakdown.year|default(0) }}, trips: {{ earnings_breakdown.year_trips|default(0) }}, date: '{{ (earnings_breakdown.year_number if earnings_breakdown.year_number is defined else '') or 'Current Year' }}' },
      total: { amount: {{ earnings_breakdown.total|default(0) }}, trips: {{ earnings_breakdown.total_trips|default(0) }}, date: 'Since joining' }
    };

    // Format currency
    function formatUGX(amount) {
      return 'UGX ' + Number(amount).toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 0 });
    }

    // Format number with commas
    function formatNumber(num) {
      return Number(num).toLocaleString();
    }

    // Update the summary card
    function updateSummaryCard(period) {
      const data = earningsData[period];
      if (!data) return;

      const mainAmount = document.getElementById('earningsMainAmount');
      const mainPeriod = document.getElementById('earningsMainPeriod');
      const changeEl = document.getElementById('earningsChange');
      const changeValue = document.getElementById('earningsChangeValue');
      const changeLabel = document.getElementById('earningsChangeLabel');

      if (mainAmount) mainAmount.textContent = formatNumber(data.amount);
      if (mainPeriod) mainPeriod.textContent = period.charAt(0).toUpperCase() + period.slice(1);

      // Calculate change vs previous period (simplified)
      const periods = ['today', 'week', 'month', 'year', 'total'];
      const currentIndex = periods.indexOf(period);
      if (currentIndex > 0 && changeEl) {
        const prevPeriod = periods[currentIndex - 1];
        const prevData = earningsData[prevPeriod];
        if (prevData && prevData.amount > 0) {
          const changePct = ((data.amount - prevData.amount) / prevData.amount * 100);
          changeValue.textContent = (changePct >= 0 ? '+' : '') + changePct.toFixed(1) + '%';
          changeLabel.textContent = 'vs ' + prevPeriod;
          changeEl.className = 'earnings-change ' + (changePct >= 0 ? 'positive' : 'negative');
          changeEl.querySelector('i').className = changePct >= 0 ? 'fa-solid fa-arrow-up' : 'fa-solid fa-arrow-down';
          changeEl.style.display = 'flex';
        } else {
          changeEl.style.display = 'none';
        }
      } else if (changeEl) {
        changeEl.style.display = 'none';
      }
    }

    // Update earnings cards
    function updateEarningsCards() {
      document.querySelectorAll('.earning-card').forEach(card => {
        const period = card.dataset.period;
        const data = earningsData[period];
        if (!data) return;

        const amountEl = card.querySelector('.earning-card-amount');
        const tripsEl = card.querySelector('.earning-card-trips span');
        const avgEl = card.querySelector('.earning-card-avg');

        if (amountEl) amountEl.textContent = formatUGX(data.amount);
        if (tripsEl) tripsEl.textContent = formatNumber(data.trips);
        if (avgEl && data.trips > 0) {
          avgEl.textContent = 'Avg: ' + formatUGX(data.amount / data.trips);
        } else if (avgEl) {
          avgEl.textContent = 'Avg: UGX 0';
        }
      });

      // Update breakdown table
      document.querySelectorAll('.breakdown-row').forEach(row => {
        const period = row.dataset.period;
        const data = earningsData[period];
        if (!data) return;

        const tripsEl = row.querySelector('.breakdown-trips');
        const avgEl = row.querySelector('.breakdown-avg');
        const amountEl = row.querySelector('.breakdown-amount');

        if (tripsEl) tripsEl.textContent = formatNumber(data.trips);
        if (avgEl && data.trips > 0) {
          avgEl.textContent = formatUGX(data.amount / data.trips);
        } else if (avgEl) {
          avgEl.textContent = 'UGX 0';
        }
        if (amountEl) amountEl.textContent = formatUGX(data.amount);
      });
    }

    // Period selector buttons
    document.querySelectorAll('.period-btn').forEach(btn => {
      btn.addEventListener('click', function() {
        const period = this.dataset.period;

        // Update active state
        document.querySelectorAll('.period-btn').forEach(b => {
          b.classList.remove('active');
          b.setAttribute('aria-selected', 'false');
        });
        this.classList.add('active');
        this.setAttribute('aria-selected', 'true');

        // Update summary card
        updateSummaryCard(period);
      });
    });

    // Initialize
    updateEarningsCards();
    updateSummaryCard('today');

    // Coordinates toggle
    document.querySelectorAll('.coords-toggle').forEach(btn => {
      btn.addEventListener('click', function() {
        const container = this.closest('.telemetry-value, .ws-v');
        if (container) {
          container.classList.toggle('show-coords');
          const hidden = container.querySelector('.coords-hidden');
          if (hidden) hidden.style.display = container.classList.contains('show-coords') ? 'inline' : 'none';
          this.querySelector('i').style.transform = container.classList.contains('show-coords') ? 'rotate(90deg)' : 'rotate(0deg)';
          this.innerHTML = container.classList.contains('show-coords')
            ? '<i class="fa-solid fa-map-pin"></i> Hide'
            : '<i class="fa-solid fa-map-pin"></i> Show';
        }
      });
    });
  });

  // Initialize status pill from existing subsystem indicators
  document.addEventListener('DOMContentLoaded', function() {
    const statusPill = document.getElementById('locationStatusPill');
    const statusDot = document.getElementById('locationStatusDot');
    const statusText = document.getElementById('locationStatusText');
    const publishStatus = document.getElementById('dcPublishStatus');
    const gpsStatus = document.getElementById('dcGpsStatus');
    const healthStatus = document.getElementById('dcHealthStatus');
    const authStatus = document.getElementById('dcAuthStatus');

    function updateStatusPill() {
      if (!statusPill) return;

      const isPublishing = publishStatus && !publishStatus.classList.contains('err') && publishStatus.textContent !== 'Idle';
      const gpsOk = gpsStatus && !gpsStatus.classList.contains('err');
      const healthOk = healthStatus && !healthStatus.classList.contains('err');
      const authOk = authStatus && !authStatus.classList.contains('err');
      const online = document.querySelector('[data-online-toggle]')?.checked === true;

      statusPill.classList.remove('status-pill--online', 'status-pill--publishing', 'status-pill--offline', 'status-pill--error');

      if (!online) {
        statusPill.classList.add('status-pill--offline');
        statusDot.style.background = 'var(--text-muted)';
        statusText.textContent = 'Offline';
      } else if (!authOk) {
        statusPill.classList.add('status-pill--error');
        statusDot.style.background = 'var(--red)';
        statusText.textContent = 'Auth required';
      } else if (!healthOk) {
        statusPill.classList.add('status-pill--error');
        statusDot.style.background = 'var(--red)';
        statusText.textContent = 'Degraded';
      } else if (isPublishing && gpsOk) {
        statusPill.classList.add('status-pill--publishing');
        statusDot.style.background = 'var(--blue)';
        statusText.textContent = 'Publishing';
      } else if (online && gpsOk) {
        statusPill.classList.add('status-pill--online');
        statusDot.style.background = 'var(--green)';
        statusText.textContent = 'Online';
      } else {
        statusPill.classList.add('status-pill--offline');
        statusDot.style.background = 'var(--text-muted)';
        statusText.textContent = 'Waiting for GPS...';
      }
    }

    // Watch for changes in subsystem indicators
    const observer = new MutationObserver(updateStatusPill);
    [publishStatus, gpsStatus, healthStatus, authStatus].forEach(el => {
      if (el) observer.observe(el, { attributes: true, childList: true, characterData: true, subtree: true });
    });

    // Initial update
    updateStatusPill();
  });
</script>

<script nonce="{{ csp_nonce }}">
  // Initialize status pill from existing subsystem indicators'''

if old_js_block in content:
    content = content.replace(old_js_block, new_js_block)
    with open(r'C:\Users\OBED\Desktop\afcon360_app\templates\transport\driver\driver_dashboard.html', 'w') as f:
        f.write(content)
    print('SUCCESS: Added earnings JavaScript')
else:
    print('ERROR: Could not find the extra_js block')
