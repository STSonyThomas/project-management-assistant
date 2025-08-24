from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Annotated, Any, Dict, Iterable, List, Optional

from pydantic import BaseModel, Field
import logging

# NOTE: `portia` is expected to be available in the runtime environment. The
# sample the user provided uses these symbols; keep the same API surface so the
# tool integrates with the rest of the project.
from portia import MultipleChoiceClarification, Tool, ToolHardError, ToolRunContext

GITHUB_API_BASE = "https://api.github.com"

logger = logging.getLogger(__name__)


class GitHubAPIError(RuntimeError):
	"""Wrapper for errors returned while contacting the GitHub API."""


def _build_headers(token: Optional[str]) -> Dict[str, str]:
	headers = {
		"Accept": "application/vnd.github.v3+json",
		"User-Agent": "sdlcApp-github-tool/1",
	}
	if token:
		headers["Authorization"] = f"token {token}"
	return headers


def _parse_link_header(link_header: Optional[str]) -> Dict[str, str]:
	"""Parse GitHub Link header into a dict of rel -> url.

	Example header: '<https://api.github.com/...&page=2>; rel="next", <...>; rel="last"'
	"""
	if not link_header:
		return {}
	parts = [p.strip() for p in link_header.split(",") if p.strip()]
	out: Dict[str, str] = {}
	for part in parts:
		if ";" not in part:
			continue
		url_part, rel_part = part.split(";", 1)
		url = url_part.strip().lstrip("<").rstrip(">").strip()
		rel = rel_part.strip().split("=", 1)[-1].strip().strip('"')
		out[rel] = url
	return out


def list_repo_issues(
	org: Annotated[str, "The GitHub organization or owner name"],
	repo: Annotated[str, "The repository name"],
	state: Annotated[str, "Issue state: 'open', 'closed', or 'all'"] = "open",
	include_pull_requests: Annotated[bool, "Include pull requests in results"] = False,
	token: Annotated[Optional[str], "GitHub Personal Access Token"] = None,
	per_page: Annotated[int, "Results per page (max 100)"] = 100,
	max_pages: Annotated[Optional[int], "Maximum number of pages to fetch"] = None,
	simplified: Annotated[bool, "Return simplified issue dicts"] = True,
	delay_between_pages: Annotated[float, "Delay (seconds) between page fetches"] = 0.0,
	label: Annotated[Optional[str | Iterable[str]], "Filter issues by label(s)"] = None,
) -> List[Dict[str, Any]]:
	"""Retrieve issues for a repository (compatible with the previous helper).

	This function is intentionally self-contained so the `GitHubIssuesTool`
	below can call it directly. It raises `GitHubAPIError` for HTTP/network
	problems and `ValueError` for bad parameters.
	"""
	if state not in {"open", "closed", "all"}:
		raise ValueError("state must be one of 'open', 'closed', 'all'")
	if per_page < 1 or per_page > 100:
		raise ValueError("per_page must be between 1 and 100")

	token = token or os.getenv("GITHUB_TOKEN")
	headers = _build_headers(token)

	# Construct base URL
	base_url = f"{GITHUB_API_BASE}/repos/{urllib.parse.quote(org)}/{urllib.parse.quote(repo)}/issues"
	params = {"state": state, "per_page": str(per_page)}
	if label:
		if isinstance(label, str):
			labels_param = label
		else:
			labels_param = ",".join(sorted(label))
		params["labels"] = labels_param
	query = urllib.parse.urlencode(params)
	url = f"{base_url}?{query}"

	all_items: List[Dict[str, Any]] = []
	page_count = 0
	while url:
		req = urllib.request.Request(url, headers=headers)
		try:
			with urllib.request.urlopen(req) as resp:
				status = resp.getcode()
				body = resp.read().decode("utf-8")
				if status >= 400:
					# Map 404 to a clear message for callers
					if status == 404:
						raise GitHubAPIError("Repository not found or inaccessible")
					raise GitHubAPIError(f"GitHub API error {status}: {body[:200]}")
				data = json.loads(body)
				if not isinstance(data, list):
					raise GitHubAPIError("Expected list response for issues endpoint")
				for item in data:
					if (not include_pull_requests) and "pull_request" in item:
						continue
					if simplified:
						all_items.append(
							{
								"number": item.get("number"),
								"title": item.get("title"),
								"state": item.get("state"),
								"created_at": item.get("created_at"),
								"updated_at": item.get("updated_at"),
								"closed_at": item.get("closed_at"),
								"url": item.get("url"),
								"html_url": item.get("html_url"),
								"user": (item.get("user") or {}).get("login"),
								"assignees": [a.get("login") for a in (item.get("assignees") or [])],
								"labels": [
									(lbl.get("name") if isinstance(lbl, dict) else lbl)
									for lbl in (item.get("labels") or [])
								],
								"comments": item.get("comments"),
								"is_pull_request": "pull_request" in item,
								"body": item.get("body"),
							}
						)
					else:
						all_items.append(item)

				# Pagination
				link_map = _parse_link_header(resp.headers.get("Link"))
				url = link_map.get("next")
		except urllib.error.HTTPError as e:  # pragma: no cover - network branch
			if e.code == 404:
				raise GitHubAPIError("Repository not found or inaccessible") from e
			raise GitHubAPIError(f"GitHub API HTTPError {e.code}: {e.read().decode('utf-8', 'ignore')}") from e
		except urllib.error.URLError as e:  # pragma: no cover - network branch
			raise GitHubAPIError(f"Network error contacting GitHub: {e}") from e

		page_count += 1
		if max_pages and page_count >= max_pages:
			break
		if url and delay_between_pages:
			time.sleep(delay_between_pages)

	return all_items


def _find_repos_partial(org: Optional[str],user:Optional[str], partial: str, token: Optional[str] = None) -> List[str]:
	"""Return a list of repo full names in `org` that contain `partial`.

	This helper pages through the org repos endpoint and performs a simple
	substring match. It is used to provide choices for a
	MultipleChoiceClarification when the requested repo is ambiguous or not
	found.
	"""
	if not org and not user:
		# raise an error
		raise ValueError("Either org or user must be specified")
	logger.debug("Entered _find_repos_partial: org=%s partial=%s", org, partial)
	token = token or os.getenv("GITHUB_TOKEN")
	headers = _build_headers(token)
	url = f"{GITHUB_API_BASE}/{"org" if org else "users"}/{urllib.parse.quote(org or user)}/repos?per_page=100"
	matches: List[str] = []
	while url:
		req = urllib.request.Request(url, headers=headers)
		try:
			with urllib.request.urlopen(req) as resp:
				body = resp.read().decode("utf-8")
				data = json.loads(body)
				if not isinstance(data, list):
					break
				for r in data:
					name = r.get("name")
					full = f"{org}/{name}"
					if partial.lower() in name.lower():
						matches.append(full)
						logger.info("Found repo: %s", full)
				link_map = _parse_link_header(resp.headers.get("Link"))
				url = link_map.get("next")
		except Exception as e:
			logger.exception("Error while fetching repos for org=%s: %s", org, e)
			break
	return matches


class GitHubIssuesToolSchema(BaseModel):
	"""Schema for the GitHubIssuesTool inputs."""

	org: str = Field(..., description="The GitHub organization / owner name")
	repo: str = Field(..., description="The repository name")
	state: str = Field("open", description="Issue state: 'open', 'closed' or 'all'")
	include_pull_requests: bool = Field(False, description="Include pull requests in results")
	token: Optional[str] = Field(None, description="GitHub Personal Access Token")
	per_page: int = Field(100, description="Results per page (max 100)")
	max_pages: Optional[int] = Field(None, description="Maximum number of pages to fetch")
	simplified: bool = Field(True, description="Return simplified issue dicts")
	delay_between_pages: float = Field(0.0, description="Delay (seconds) between page fetches")
	label: Optional[Iterable[str]] = Field(None, description="Filter issues by label(s)")


class GitHubIssuesTool(Tool[List[Dict[str, Any]]]):
	"""Tool wrapper around `list_repo_issues` that integrates with portia."""

	id: str = "github_issues_tool"
	name: str = "GitHub issues tool"
	description: str = "Fetch issues for a GitHub repository"
	args_schema: type[BaseModel] = GitHubIssuesToolSchema
	output_schema:tuple[str,str] = ("list[dict]", "A list of issue dicts (simplified by default)")

	def run(
		self,
		ctx: ToolRunContext,
		org: str,
		repo: str,
		state: str = "open",
		include_pull_requests: bool = False,
		token: Optional[str] = None,
		per_page: int = 100,
		max_pages: Optional[int] = None,
		simplified: bool = True,
		delay_between_pages: float = 0.0,
		label: Optional[Iterable[str]] = None,
	) -> List[Dict[str, Any]] | MultipleChoiceClarification:
		"""Run the tool and return issues or a MultipleChoiceClarification.

		If the exact repo cannot be found, the tool attempts to suggest repo
		full names (org/<repo>) that match the provided repo string and will
		return a MultipleChoiceClarification letting the user pick one.
		"""
		try:
			issues = list_repo_issues(
				org=org,
				repo=repo,
				state=state,
				include_pull_requests=include_pull_requests,
				token=token,
				per_page=per_page,
				max_pages=max_pages,
				simplified=simplified,
				delay_between_pages=delay_between_pages,
				label=label,
			)
		except GitHubAPIError as e:
			# Try to provide suggestions for repo names if possible
			suggestions = _find_repos_partial(org=None, user=org, partial=repo, token=token)
			if suggestions:
				return MultipleChoiceClarification(
					plan_run_id=getattr(ctx, "plan_run", None).id if getattr(ctx, "plan_run", None) else None,
					argument_name="repo",
					user_guidance=f"Could not retrieve issues for '{org}/{repo}'. Did you mean one of these?",
					options=suggestions,
				)
			raise ToolHardError(str(e))

		if not issues:
			# If no issues were found, try to offer repository suggestions
			suggestions = _find_repos_partial(org=None,user=org, partial=repo, token=token)
			if suggestions:
				return MultipleChoiceClarification(
					plan_run_id=getattr(ctx, "plan_run", None).id if getattr(ctx, "plan_run", None) else None,
					argument_name="repo",
					user_guidance=f"No issues found for '{org}/{repo}'. Pick a repository to try instead:",
					options=suggestions,
				)

		return issues
