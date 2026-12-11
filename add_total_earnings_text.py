with open(r'C:\Users\OBED\Desktop\afcon360_app\templates\transport\driver\driver_dashboard.html', 'r') as f:
    content = f.read()

# Find the earnings summary card and add the 'Total captured earnings' text
old_card = '''    <div class="earnings-summary" id="earningsSummary">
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
    </div>'''

new_card = '''    <div class="earnings-summary" id="earningsSummary">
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
      <div style="margin-top: 16px; padding-top: 16px; border-top: 1px solid rgba(255,255,255,0.2); display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;">
        <span style="font-size: 0.8rem; color: rgba(255,255,255,0.9); font-weight: 500;">Total captured earnings</span>
        <span style="font-size: 0.7rem; color: rgba(255,255,255,0.7);">Net of platform commission</span>
      </div>
    </div>'''

if old_card in content:
    content = content.replace(old_card, new_card)
    with open(r'C:\Users\OBED\Desktop\afcon360_app\templates\transport\driver\driver_dashboard.html', 'w') as f:
        f.write(content)
    print('SUCCESS: Added Total captured earnings text')
else:
    print('ERROR: Could not find the earnings summary card')
