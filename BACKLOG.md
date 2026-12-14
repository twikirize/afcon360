# BACKLOG

## Owner MFA Login Flow Issue

### Issue Summary
When MFA is required for owner login, the system currently re-prompts for the **full credential set** (name/password) after the initial authentication, instead of only prompting for the MFA code. This creates a poor user experience where users must re-enter credentials they already provided.

### Current Behavior
1. User enters credentials (identifier/password) at login
2. System validates credentials
3. MFA is required (based on `owner_mfa_required()` check)
4. **Current**: System re-prompts for **all credentials** (identifier + password) again
5. **Desired**: System should only prompt for **MFA code** after initial successful authentication

### Desired Behavior
1. User enters credentials (identifier/password) at login
2. System validates credentials successfully
3. If MFA is required (`owner_mfa_required()` returns True)
4. **Only** prompt for MFA code (not re-prompt for identifier/password)
5. User enters MFA code
6. System validates MFA code
7. Access granted

### Technical Context
- **Location**: `app/auth/mobile_api.py` - Mobile auth endpoints
- **Location**: `app/auth/routes.py` - MFA verification functions `_verify_mfa_token()`, `_owner_has_active_totp()`
- **Location**: `app/auth/security_policy.py` - `owner_mfa_required()` function
- **Related code**: `app/auth/mobile_tokens.py` - Token issue/revocation
- **Affected roles**: Owner, Super Admin (MFA is enforced for owners)

### affected flows:
- Owner login via mobile app
- Owner authentication with MFA requirement
- Any flow where `owner_mfa_required()` returns True

### Proposed Solution
Modify the login/post-auth flow so that after initial credential validation and MFA requirement check, only the MFA code prompt is shown (not re-prompt for identifier/password).

**Code locations that would need modification:**
- `app/auth/mobile_api.py` - The login and auth flow endpoints
- `app/auth/routes.py` - The MFA verification flow
- `app/auth/security_policy.py` - The `owner_mfa_required()` function

### Security Considerations
- ⚠️ **Do not modify authentication code** without explicit authorization (AGENTS.md §34, §48)
- ⚠️ **Any flow restructuring must go through proper authorization channels**
- ⚠️ **Security controls must not be weakened** - any changes must maintain or improve security posture
- ✅ **This is a UX improvement** that, if properly authorized, can enhance user experience while maintaining security

### Proposed Implementation Approach
1. **Submit through official channels** - Project issue tracker with detailed description
2. **Await formal review** - Security team evaluates the UX improvement
3. **If authorized**, modify the flow to show MFA prompt only after initial auth
4. **Test the flow** - Ensure MFA still works correctly with the new flow
5. **Document the change** - Update documentation and add to release notes

### Related Backlog Items
- This issue should be tracked alongside other authentication/UX improvements
- May be prioritized based on user feedback and security review
- Related to: MFA setup/backup codes, owner authentication flows

### Priority
- **Priority**: Medium (UX improvement, not security critical)
- **Dependencies**: Requires formal authorization per AGENTS.md §34, §48
- **Estimated effort**: Medium (code modification + testing)

### Related Issues
- MFA backup code recovery (already addressed in this backlog)
- MFA enrollment flow for new owners
- MFA reset procedures for locked-out owners

---
*Backlog entry created for tracking MFA login flow improvement.*