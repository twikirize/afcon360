# `update_apk.md` has moved

The User/Driver release procedure lives in **[`mobile/docs/update_apk.md`](mobile/docs/update_apk.md)**.
That file is the only enforced copy.

This path is retained as a pointer only. It is **not** a second constitution, and it must not be
edited as one.

## Why this file was emptied

- Every reference in the repository points at `mobile/docs/update_apk.md`: the release contract test
  (`.github/scripts/check-preview-ota-contract.mjs`), `AGENTS.md`, and
  `docs/engineering/PRE_PR_CHECKS.md`. Nothing references this path.
- The contract test asserts the literal strings `Automatic publishing`, `Manual publishing` and
  `force_preview_ota_republish`. Only the `mobile/docs` copy satisfies it.
- This copy had drifted into a broken state: section `4.4 Automatic publish after a merge` and a
  `4.5` section each appeared **twice** — an appended edit rather than a replacement — and its
  troubleshooting table still named Preview runtime `1.0.2` while the shipped runtime is `1.0.3`.

Two copies of a release procedure guarantee that one of them is wrong. The previous full text is not
lost: recover it with

```powershell
git show 6b0ce09b:update_apk.md
```

If you came here looking for the build or publish steps, open
[`mobile/docs/update_apk.md`](mobile/docs/update_apk.md) and run Part B of
[`docs/engineering/PRE_PR_CHECKS.md`](docs/engineering/PRE_PR_CHECKS.md) before shipping.
