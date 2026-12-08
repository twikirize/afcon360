with open('templates/kyc/verify_upload.html', 'r') as f:
    content = f.read()

old = """            {# \u2014 INDIVIDUAL KYC TAB \u2014 #}
            {% if show_individual %}
            <div class="kyc-pane active" id="pane-individual">
              <p class="kyc-desc">
                {% if identity_verified %}Manage your verification documents.{% else %}Upload a valid government ID to verify your identity.{% endif %}
                <span class="kyc-tier-pill">Tier 2 Required</span>
              </p>"""

new = """            {# \u2014 INDIVIDUAL KYC TAB \u2014 #}
            {% if show_individual %}
            <div class="kyc-pane active" id="pane-individual">
              {% if is_selfie_only %}
              {# \u2014 SELFIE-ONLY MODE \u2014 #}
              <p class="kyc-desc">
                Upload a live selfie to complete your identity verification.
                <span class="kyc-tier-pill">Required for Tier 2</span>
              </p>

              {% if latest_record and latest_record.selfie_url %}
              <div class="kyc-alert-info" style="align-items: flex-start;">
                <i class="bi bi-patch-check-fill me-2" style="color: #166534;"></i>
                <div>
                  <strong>Selfie already submitted.</strong>
                  <p class="mb-2">Your selfie is attached to your verification record and under review.</p>
                  <a href="{{ url_for('kyc.status') }}" class="btn btn-outline-success btn-sm">View verification status</a>
                </div>
              </div>
              {% else %}
              <form method="POST" action="{{ url_for('kyc.upload_selfie') }}" id="selfieForm" class="kyc-form-pure" enctype="multipart/form-data">
                <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">

                <div class="kyc-field-group">
                  <label class="kyc-label">Selfie Capture <span class="kyc-req">*</span> <span>(Required for identity verification)</span></label>
                  <span class="kyc-help">Use the live camera to take your selfie. Your face, shoulders, and upper chest must be clearly visible.</span>

                  <div class="sc-wrap">
                    <div id="selfie-capture" class="sc-anchor"></div>
                    <input type="hidden" name="selfie_data_url" id="selfie_data_url" value="">
                    <input type="hidden" name="selfie_captured" id="selfie_captured" value="0">
                    <input type="hidden" name="selfie_pair_nonce" id="selfie_pair_nonce" value="">
                    <input type="file" class="sc-hidden-input" id="selfie_file" name="selfie_file"
                           accept="image/*" capture="user" style="position:absolute;width:1px;height:1px;opacity:0;overflow:hidden;">
                  </div>
                  <noscript>
                    <input type="file" class="kyc-input-file mt-2" id="selfie_file_noscript" name="selfie_file" accept="image/*" capture="user">
                    <span class="kyc-help">JavaScript is required for live camera capture. You can still upload a selfie photo file.</span>
                  </noscript>

                  <div class="kyc-phone-pair mt-3" id="kyc-phone-pair">
                    <button type="button" class="kyc-phone-pair-toggle" id="kyc-phone-pair-btn">
                      <i class="bi bi-phone me-1"></i> No camera? Use your phone to take the selfie
                    </button>
                    <div id="kyc-phone-pair-panel" class="kyc-phone-pair-panel" style="display:none;">
                      <p class="kyc-help">A timed, single-use link will appear. Scan the QR code with your phone's camera, take the selfie there, and it will be sent to this computer automatically.</p>
                      <div id="kyc-phone-pair-status" class="kyc-phone-pair-status"></div>
                    </div>
                  </div>
                </div>

                <div class="sc-guide-explainer">
                  <h4><i class="bi bi-person-check"></i> Selfie Requirements</h4>
                  <ul class="sc-guide-items">
                    <li class="sc-guide-item">
                      <span class="sc-guide-item-icon do"><i class="bi bi-check-lg"></i></span>
                      <span><strong>Face clearly visible</strong> \u2014 centered, looking directly at the camera, with a neutral expression.</span>
                    </li>
                    <li class="sc-guide-item">
                      <span class="sc-guide-item-icon do"><i class="bi bi-check-lg"></i></span>
                      <span><strong>Shoulders and upper chest visible</strong> \u2014 the guide oval should frame your head and shoulders.</span>
                    </li>
                    <li class="sc-guide-item">
                      <span class="sc-guide-item-icon do"><i class="bi bi-check-lg"></i></span>
                      <span><strong>Good lighting</strong> \u2014 face should be well-lit from the front, not from behind or in shadow.</span>
                    </li>
                    <li class="sc-guide-item">
                      <span class="sc-guide-item-icon dont"><i class="bi bi-x-lg"></i></span>
                      <span><strong>No sunglasses, hats, or face coverings</strong> that hide your eyes or face.</span>
                    </li>
                    <li class="sc-guide-item">
                      <span class="sc-guide-item-icon dont"><i class="bi bi-x-lg"></i></span>
                      <span><strong>No other people</strong> in the frame \u2014 the selfie must be only you.</span>
                    </li>
                  </ul>
                </div>

                <div class="kyc-field-group">
                  <button type="button" class="kyc-toggle-link" data-toggle-target="selfieUrlOption">Have a selfie URL instead?</button>
                  <div id="selfieUrlOption" class="kyc-collapsible-area" style="display:none;">
                    <input type="url" class="kyc-input mt-2" id="selfie_url" name="selfie_url"
                           placeholder="https://storage.example.com/selfies/user-123.jpg">
                  </div>
                </div>

                <div class="kyc-submit-wrap d-flex flex-column gap-2">
                  <button type="submit" class="kyc-submit-btn" id="kycSubmitBtn">
                    <i class="bi bi-cloud-upload me-1"></i> Submit Selfie for Review
                  </button>
                  <a href="{{ url_for('kyc.status') }}" class="btn btn-outline-secondary">Back to verification status</a>
                </div>
              </form>
              {% endif %}
              {% else %}
              {# \u2014 REGULAR ID DOCUMENT MODE \u2014 #}
              <p class="kyc-desc">
                {% if identity_verified %}Manage your verification documents.{% else %}Upload a valid government ID to verify your identity.{% endif %}
                <span class="kyc-tier-pill">Tier 2 Required</span>
              </p>"""

if old in content:
    content = content.replace(old, new)
    with open('templates/kyc/verify_upload.html', 'w') as f:
        f.write(content)
    print("SUCCESS: Template updated!")
else:
    print("OLD TEXT NOT FOUND!")
    # Try to find a partial match
    if "INDIVIDUAL KYC TAB" in content:
        print("Found 'INDIVIDUAL KYC TAB' in content")
    else:
        print("'INDIVIDUAL KYC TAB' NOT in content")
    if "identity_verified" in content:
        print("Found 'identity_verified' in content")
    else:
        print("'identity_verified' NOT in content")