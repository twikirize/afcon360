# Owner Login and MFA Recovery Guide

Plain-English guide for the Pamoja platform owner.

This guide covers:

- signing in as the owner
- regaining access if the authenticator phone is lost
- creating new owner backup codes safely
- replacing the authenticator app
- navigating the owner MFA settings

## Important before you start

- Use the owner username/email and password you already have.
- Keep your phone or authenticator app with you if possible.
- Owner backup codes are **not** shown in the website. They are generated only from the server console.
- The server-console command in this guide works **after this release has been deployed**. If the command says “No such command”, the server is still running the old version.
- Never share codes, passwords, SSH keys, or `ENCRYPTION_KEY` in chat, email, GitHub, screenshots, or tickets.

## 1. Normal owner sign-in

1. Open `https://www.pamoja.space/login`.
2. Enter the owner username or email and password.
3. When asked for the authenticator code, open your authenticator app and enter the current 6-digit code.
4. You are now signed in.

Links you will use:

- Owner settings: `https://www.pamoja.space/admin/owner/settings`
- Your MFA status: `https://www.pamoja.space/mfa/status`
- Replace authenticator: `https://www.pamoja.space/mfa/setup`

## 2. If the authenticator phone is lost, but you still have a backup code

A backup code is an 8-character code you saved when you set up MFA. Each code works once.

1. Open `https://www.pamoja.space/login`.
2. Enter the owner username or email and password.
3. On the MFA screen, choose the backup-code option.
4. Enter one unused backup code.
5. You are signed in. The used code is now invalid.

Immediately after signing in:

1. Open `https://www.pamoja.space/mfa/status`.
2. Click **Replace authenticator**.
3. Follow the page to scan the new QR code with your new phone or authenticator app.
4. Confirm the new 6-digit code.
5. Save the new backup codes shown on the screen. They are shown once.

## 3. If the authenticator phone is lost and you have no backup codes

You need SSH access to Server 1.

1. Connect to Server 1 from your laptop:

   ```powershell
   ssh -i "C:\Users\OBED\Downloads\ssh-key-2026-08-28.key" ubuntu@150.230.155.121
   ```

2. Run the owner backup-code command inside the web container:

   ```bash
   docker exec -it afcon360_web env FLASK_APP=app.py flask owner-mfa-backup-codes --username OBED
   ```

   Replace `OBED` with the owner username if it is different.

3. Read the warning and type `y` to continue.
4. The terminal prints 10 new backup codes **once**.
5. Save them immediately in an encrypted password manager or an offline safe place.
6. Clear the terminal screen and scrollback after saving.
7. Go back to `https://www.pamoja.space/login`.
8. Enter the owner username/email and password.
9. Use one of the new backup codes as the MFA code.
10. Open `https://www.pamoja.space/mfa/status` and click **Replace authenticator** to enroll your new phone.
11. Save the new backup codes shown after enrollment.

Note: creating new backup codes immediately invalidates all older backup codes. The owner’s old authenticator app may still work until you replace it, but replacing it is the safe next step.

## 4. If you want to reset backup codes while you still have the authenticator

Because owner backup codes are intentionally not regenerated from the website, use the server command in section 3 even if your authenticator still works.

Optional: skip the confirmation prompt with `--yes` only when you are sure:

```bash
docker exec -it afcon360_web env FLASK_APP=app.py flask owner-mfa-backup-codes --username OBED --yes
```

Do not use `--yes` unless you have already checked the username and you are ready to invalidate the old codes.

## 5. Navigating the owner MFA settings

### Owner settings page

Open `https://www.pamoja.space/admin/owner/settings`.

Find the **Owner MFA** section. You can:

- turn owner MFA enforcement on or off
- see whether MFA is required

If your last authenticator verification was more than five minutes ago, the page asks for a current 6-digit authenticator code. Enter the code from your authenticator app and save. The setting will not change without a valid code.

### Your MFA status page

Open `https://www.pamoja.space/mfa/status`.

You will see:

- whether your authenticator app is enabled
- how many backup codes are still available
- a **Replace authenticator** button

For the platform owner, the page does **not** show a “Regenerate backup codes” button. That is intentional. Owner backup codes are created only with the server-console command in section 3.

For non-owner accounts, the page shows a regeneration form that asks for the current 6-digit authenticator code. After success, the new codes are shown once on that page. Refresh or leave the page and they are gone.

### Replace authenticator

Click **Replace authenticator** on `/mfa/status`, or open `https://www.pamoja.space/mfa/setup`.

This replaces the old authenticator secret and creates a new set of backup codes. Use this after recovery with a backup code or when you change phones.

## 6. Keeping backup codes safe

Treat backup codes like bank recovery codes:

- Save them in an encrypted password manager or offline vault.
- Keep them somewhere separate from the phone that holds the authenticator app.
- Do not put them in email, chat, GitHub, server files, screenshots, or notes apps.
- Do not reuse a code. Each code works once.
- After saving codes from the terminal, clear the terminal scrollback.
- If you lose a code or think someone saw it, regenerate the owner codes with the server command.

## 7. Common messages and what they mean

| Message | What it means | What to do |
|---|---|---|
| “The authenticator-app code is invalid or has expired.” | The code is wrong, old, or your phone clock is off. | Check the phone clock is set automatically, wait for a new code, enter the current 6-digit code. |
| “For security, enter a current 6-digit authenticator-app code…” | The page needs a fresh code before saving. | Open the authenticator app, enter the current code, save again. |
| “Owner backup codes are managed from the server console…” | Owner backup-code regeneration is intentionally disabled on the website. | Run the server command in section 3. |
| “Refusing: target owner has no active authenticator app.” | The owner account has no active TOTP factor. | Set up an authenticator app first, then run the command again. |
| “No such command: owner-mfa-backup-codes” | The server does not have the new release yet. | Deploy the new code to Server 1 first. |
| Too many login attempts / 429 | Login rate limit was reached. | Wait for the limit window to pass, then try again. |
| SSH key permission error on Windows | Windows is allowing other users to read the key file. | Fix the key file permissions or use a key path your SSH client accepts. |

## 8. Quick recovery checklist

- [ ] I can log in with password + authenticator code.
- [ ] I have a backup code saved somewhere safe.
- [ ] If my phone is lost, I know to use a backup code, then click **Replace authenticator**.
- [ ] If I have no backup codes, I know to run `owner-mfa-backup-codes` on Server 1.
- [ ] After enrolling a new phone, I saved the new backup codes shown once.
- [ ] I never share codes or encryption keys in chat or email.
