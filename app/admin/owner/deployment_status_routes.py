"""Owner-only record of the deployed Git revision and its distance from GitHub.

This page records deployment facts supplied by the operator after checking the
server checkout. It does not inspect the live filesystem, run git, pull code, or
deploy anything. GitHub comparison is read-only and is initiated explicitly.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.admin.owner.audit import audit_owner_action
from app.admin.owner.decorators import owner_or_superadmin_required, owner_required
from app.models.system_config import SystemConfig

logger = logging.getLogger(__name__)

deployment_status_bp = Blueprint(
    "deployment_status",
    __name__,
    url_prefix="/deployment-status",
)

GITHUB_REPOSITORY = "twikirize/afcon360"
GITHUB_API_ROOT = "https://api.github.com/repos/" + GITHUB_REPOSITORY
_ALLOWED_ENVIRONMENTS = frozenset({"production", "staging", "development", "other"})
_BRANCH_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,119}$", re.ASCII)
_COMMIT_SHA_PATTERN = re.compile(r"^[0-9a-fA-F]{40}$", re.ASCII)


def _valid_branch_name(value: str) -> bool:
    """Accept ordinary Git branch/ref names while excluding unsafe path forms."""
    if not isinstance(value, str) or not _BRANCH_PATTERN.fullmatch(value):
        return False
    return not (
        value.startswith(("/", "-", "."))
        or value.endswith(("/", ".", ".lock"))
        or "//" in value
        or ".." in value
        or "@{" in value
        or any(part in {"", ".", ".."} for part in value.split("/"))
    )


def _read_deployment_record() -> dict:
    """Read the last owner-recorded deployment and comparison snapshot."""
    return {
        "environment": SystemConfig.get("DEPLOYMENT_ENVIRONMENT", "production"),
        "release_label": SystemConfig.get("DEPLOYMENT_RELEASE_LABEL", ""),
        "branch": SystemConfig.get("DEPLOYED_GIT_BRANCH", ""),
        "commit_sha": SystemConfig.get("DEPLOYED_GIT_SHA", ""),
        "commit_date": SystemConfig.get("DEPLOYED_GIT_COMMIT_DATE", ""),
        "deployed_date": SystemConfig.get("DEPLOYMENT_DEPLOYED_DATE", ""),
        "compare_branch": SystemConfig.get("DEPLOYMENT_COMPARE_BRANCH", "main"),
        "notes": SystemConfig.get("DEPLOYMENT_RELEASE_NOTES", ""),
        "comparison": SystemConfig.get("DEPLOYMENT_GITHUB_COMPARISON", {}),
    }


def _set_deployment_value(key: str, value, *, updated_by: int) -> None:
    SystemConfig.set(
        key,
        value,
        value_type="str",
        category="deployment",
        description=f"Owner-maintained deployment tracking: {key}",
        updated_by=updated_by,
        commit=False,
    )


def _github_api_get(path: str) -> dict:
    """Fetch one public GitHub API resource without requiring a stored token."""
    request_url = f"{GITHUB_API_ROOT}/{path.lstrip('/')}"
    req = Request(
        request_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Pamoja-Owner-Deployment-Tracker",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="GET",
    )
    with urlopen(req, timeout=8) as response:
        import json

        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("GitHub returned an unexpected response.")
    return payload


def _commit_date(commit_payload: dict) -> str:
    """Return the committer date for a GitHub commit payload, if present."""
    commit_data = commit_payload.get("commit") or {}
    committer = commit_data.get("committer") or {}
    author = commit_data.get("author") or {}
    raw_date = committer.get("date") or author.get("date")
    if not isinstance(raw_date, str):
        return ""
    try:
        return datetime.fromisoformat(raw_date.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return ""


def _comparison_summary(reference_ahead_by: int, deployed_ahead_by: int) -> tuple[str, str]:
    """Describe the relationship from the deployed SHA to the reference branch."""
    if reference_ahead_by and deployed_ahead_by:
        return (
            "diverged",
            f"The deployed revision and reference branch have diverged: "
            f"{reference_ahead_by} reference commits and {deployed_ahead_by} deployed-only commits.",
        )
    if reference_ahead_by:
        return (
            "behind",
            f"The deployed revision is {reference_ahead_by} commit(s) behind the reference branch.",
        )
    if deployed_ahead_by:
        return (
            "ahead",
            f"The deployed revision is {deployed_ahead_by} commit(s) ahead of the reference branch.",
        )
    return ("aligned", "The deployed revision matches the reference branch.")


@deployment_status_bp.route("/", methods=["GET"], endpoint="index")
@owner_or_superadmin_required
@audit_owner_action("viewed_deployment_status", "deployment")
def deployment_status_page():
    """Display the last recorded deployed revision and its last comparison."""
    return render_template(
        "owner/deployment_status.html",
        deployment=_read_deployment_record(),
        repository=GITHUB_REPOSITORY,
    )


@deployment_status_bp.route("/record", methods=["POST"], endpoint="save_record")
@owner_required
@audit_owner_action("updated_deployment_record", "deployment")
def save_deployment_record():
    """Save the deployed branch, full commit SHA, dates and compare target."""
    environment = (request.form.get("environment") or "production").strip().lower()
    release_label = (request.form.get("release_label") or "").strip()
    branch = (request.form.get("branch") or "").strip()
    commit_sha = (request.form.get("commit_sha") or "").strip().lower()
    commit_date = (request.form.get("commit_date") or "").strip()
    deployed_date = (request.form.get("deployed_date") or "").strip()
    compare_branch = (request.form.get("compare_branch") or "main").strip()
    notes = (request.form.get("notes") or "").strip()

    if environment not in _ALLOWED_ENVIRONMENTS:
        flash("Choose a valid deployment environment.", "danger")
        return redirect(url_for("admin.owner.deployment_status.index"))
    if not _valid_branch_name(branch):
        flash("Enter a valid deployed Git branch name.", "danger")
        return redirect(url_for("admin.owner.deployment_status.index"))
    if not _COMMIT_SHA_PATTERN.fullmatch(commit_sha):
        flash("Enter the full 40-character Git commit SHA from the server checkout.", "danger")
        return redirect(url_for("admin.owner.deployment_status.index"))
    if not _valid_branch_name(compare_branch):
        flash("Enter a valid GitHub reference branch (normally main).", "danger")
        return redirect(url_for("admin.owner.deployment_status.index"))

    for field_label, value in (("commit date", commit_date), ("deployment date", deployed_date)):
        try:
            datetime.strptime(value, "%Y-%m-%d")
        except (TypeError, ValueError):
            flash(f"Enter a valid {field_label}.", "danger")
            return redirect(url_for("admin.owner.deployment_status.index"))

    if len(release_label) > 100 or len(notes) > 1500:
        flash("The release label or notes are too long.", "danger")
        return redirect(url_for("admin.owner.deployment_status.index"))

    try:
        updated_by = current_user.id
        values = {
            "DEPLOYMENT_ENVIRONMENT": environment,
            "DEPLOYMENT_RELEASE_LABEL": release_label,
            "DEPLOYED_GIT_BRANCH": branch,
            "DEPLOYED_GIT_SHA": commit_sha,
            "DEPLOYED_GIT_COMMIT_DATE": commit_date,
            "DEPLOYMENT_DEPLOYED_DATE": deployed_date,
            "DEPLOYMENT_COMPARE_BRANCH": compare_branch,
            "DEPLOYMENT_RELEASE_NOTES": notes,
        }
        for key, value in values.items():
            _set_deployment_value(key, value, updated_by=updated_by)
        # A changed SHA/reference invalidates the last comparison.
        SystemConfig.set(
            "DEPLOYMENT_GITHUB_COMPARISON",
            {},
            value_type="json",
            category="deployment",
            description="Last explicit comparison with the selected GitHub branch.",
            updated_by=updated_by,
            commit=False,
        )
        from app.extensions import db

        db.session.commit()
        flash("Deployment record saved. Refresh the GitHub comparison to check its current distance from the reference branch.", "success")
    except Exception:
        from app.extensions import db

        db.session.rollback()
        logger.exception("Could not save the owner-maintained deployment record")
        flash("The deployment record could not be saved.", "danger")

    return redirect(url_for("admin.owner.deployment_status.index"))


@deployment_status_bp.route("/compare", methods=["POST"], endpoint="refresh_comparison")
@owner_required
@audit_owner_action("refreshed_deployment_comparison", "deployment")
def refresh_deployment_comparison():
    """Compare the recorded deployed SHA with the selected public GitHub branch."""
    from app.extensions import db

    deployment = _read_deployment_record()
    deployed_sha = (deployment.get("commit_sha") or "").strip().lower()
    compare_branch = (deployment.get("compare_branch") or "main").strip()

    if not _COMMIT_SHA_PATTERN.fullmatch(deployed_sha):
        flash("Save a full deployed commit SHA before requesting a comparison.", "warning")
        return redirect(url_for("admin.owner.deployment_status.index"))
    if not _valid_branch_name(compare_branch):
        flash("The saved reference branch is invalid. Update the deployment record first.", "danger")
        return redirect(url_for("admin.owner.deployment_status.index"))

    try:
        encoded_branch = quote(compare_branch, safe="")
        target_commit = _github_api_get(f"commits/{encoded_branch}")
        comparison = _github_api_get(
            f"compare/{deployed_sha}...{encoded_branch}"
        )

        reference_sha = str(target_commit.get("sha") or "").lower()
        if not _COMMIT_SHA_PATTERN.fullmatch(reference_sha):
            raise ValueError("GitHub did not return a valid reference commit SHA.")

        reference_ahead_by = int(comparison.get("ahead_by", 0))
        deployed_ahead_by = int(comparison.get("behind_by", 0))
        if min(reference_ahead_by, deployed_ahead_by) < 0:
            raise ValueError("GitHub returned invalid comparison counts.")

        status, summary = _comparison_summary(
            reference_ahead_by,
            deployed_ahead_by,
        )
        reference_message_lines = (
            (target_commit.get("commit") or {}).get("message") or ""
        ).splitlines()
        reference_message = (
            str(reference_message_lines[0])[:180]
            if reference_message_lines else ""
        )
        result = {
            "status": status,
            "summary": summary,
            "repository": GITHUB_REPOSITORY,
            "deployed_sha": deployed_sha,
            "reference_branch": compare_branch,
            "reference_sha": reference_sha,
            "reference_commit_date": _commit_date(target_commit),
            "reference_commit_message": reference_message,
            "reference_ahead_by": reference_ahead_by,
            "deployed_ahead_by": deployed_ahead_by,
            "merge_base_sha": str(
                ((comparison.get("merge_base_commit") or {}).get("sha") or "")
            ),
            "compare_url": (
                f"https://github.com/{GITHUB_REPOSITORY}/compare/"
                f"{deployed_sha}...{encoded_branch}"
            ),
            "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        SystemConfig.set(
            "DEPLOYMENT_GITHUB_COMPARISON",
            result,
            value_type="json",
            category="deployment",
            description="Last explicit comparison of the recorded deployed revision with GitHub.",
            updated_by=current_user.id,
            commit=False,
        )
        db.session.commit()
        if status == "aligned":
            flash("Deployment is aligned with the selected GitHub branch.", "success")
        elif status == "behind":
            flash(
                f"The recorded deployment is behind {compare_branch} by {reference_ahead_by} commit(s).",
                "warning",
            )
        elif status == "ahead":
            flash(
                f"The recorded deployment is ahead of {compare_branch} by {deployed_ahead_by} commit(s).",
                "info",
            )
        else:
            flash(summary, "warning")
    except (HTTPError, URLError, TimeoutError, ValueError, KeyError, TypeError):
        db.session.rollback()
        logger.exception("GitHub deployment comparison failed")
        flash(
            "GitHub could not verify this comparison. Check the repository/ref and try again; no deployment was changed.",
            "danger",
        )
    except Exception:
        db.session.rollback()
        logger.exception("Unexpected deployment comparison failure")
        flash("The GitHub comparison failed unexpectedly. No deployment was changed.", "danger")

    return redirect(url_for("admin.owner.deployment_status.index"))
