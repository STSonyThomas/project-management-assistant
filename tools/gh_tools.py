"""GitHub helper utilities.

This module currently provides a function to retrieve issues from a GitHub
repository given an organization (owner) and repository name.

Network access: The function uses the public GitHub REST API v3. For higher
rate limits or for private repositories provide a Personal Access Token via
either the function parameter `token` or the environment variable
`GITHUB_TOKEN`.

The function intentionally avoids adding third-party dependencies and relies
solely on the Python standard library (urllib) so that no additional package
installation is required.
"""

from __future__ import annotations

from typing import Iterable, List, Dict, Any, Optional,Annotated
from portia import tool
import os
import json
import urllib.request
import urllib.error
import urllib.parse
import time
from portia import ValueConfirmationClarification
GITHUB_API_BASE = "https://api.github.com"

class GitHubAPIError(RuntimeError):
	"""Raised when the GitHub API returns a non-success status code."""
	pass


def _build_headers(token: Optional[str]) -> Dict[str, str]:
	headers = {
		"Accept": "application/vnd.github+json",
		"User-Agent": "sdlcapp-gh-tools"
	}
	if token:
		headers["Authorization"] = f"Bearer {token}"
	return headers


def _parse_link_header(link_header: str | None) -> Dict[str, str]:
	"""Parse RFC 5988 Link header into a relation->URL mapping."""
	if not link_header:
		return {}
	parts = link_header.split(',')
	out: Dict[str, str] = {}
	for part in parts:
		section = part.strip().split(';')
		if len(section) < 2:
			continue
		url_part = section[0].strip()
		if not (url_part.startswith('<') and url_part.endswith('>')):
			continue
		url = url_part[1:-1]
		rel = None
		for sec in section[1:]:
			sec = sec.strip()
			if sec.startswith('rel='):
				rel_val = sec[4:].strip('"')
				rel = rel_val
				break
		if rel:
			out[rel] = url
	return out


@tool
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
	"""Retrieve issues for a repository.

	Parameters
	----------
	org : str
		The GitHub organization / owner name.
	repo : str
		The repository name.
	state : str, default "open"
		Filter by state ("open", "closed", or "all").
	include_pull_requests : bool, default False
		If False, entries that are pull requests (GitHub returns them in the
		issues endpoint) will be filtered out (they contain a 'pull_request'
		key). If True, they are included in the results.
	token : str | None
		Personal Access Token. If not provided, will look for the
		environment variable GITHUB_TOKEN. Unauthenticated requests are
		subject to very low rate limits (60/hour shared per IP).
	per_page : int, default 100
		Results per page (max 100 allowed by API).
	max_pages : int | None
		Optional cap on number of pages to fetch (for very large repos).
	simplified : bool, default True
		If True, return a distilled list of issues with common fields; if
		False, return the raw JSON objects from GitHub.
	delay_between_pages : float, default 0.0
		Optional sleep (seconds) between page fetches to be polite or avoid
		secondary rate limits.
	label : Iterable[str] | str | None, default None
		One or more labels to filter by. Accepts a single string (single label)
		or an iterable of strings. When multiple labels are provided, GitHub
		returns issues that have ALL of the labels (logical AND per API docs).

	Returns
	-------
	list[dict]
		A list of issue dictionaries (simplified or raw as requested).

	Raises
	------
	GitHubAPIError
		On HTTP errors other than 304 (not modified) or 404 (not found).
	ValueError
		If invalid parameters are supplied.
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
	print("Entering the url")
	numberOfTimesExecuted=0
	while url:
		numberOfTimesExecuted+=1
		print(f"Number of times executed:{numberOfTimesExecuted}")
		req = urllib.request.Request(url, headers=headers)
		try:
			with urllib.request.urlopen(req) as resp:
				status = resp.getcode()
				body = resp.read().decode("utf-8")
				if status >= 400:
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


__all__ = ["list_repo_issues", "GitHubAPIError"]


@tool
def list_repo_pull_requests(
	org: Annotated[str, "The GitHub organization or owner name"],
	repo: Annotated[str, "The repository name"],
	state: Annotated[str, "Pull request state: 'open', 'closed', or 'all'"] = "open",
	token: Annotated[Optional[str], "GitHub Personal Access Token"] = None,
	per_page: Annotated[int, "Results per page (max 100)"] = 100,
	max_pages: Annotated[Optional[int], "Maximum number of pages to fetch"] = None,
	simplified: Annotated[bool, "Return simplified PR dicts"] = True,
	delay_between_pages: Annotated[float, "Delay (seconds) between page fetches"] = 0.0,
) -> List[Dict[str, Any]]:
	"""Retrieve pull requests for a repository.

	Similar to :func:`list_repo_issues` but targets the pulls endpoint and
	returns pull request objects (optionally simplified).
	"""
	if state not in {"open", "closed", "all"}:
		raise ValueError("state must be one of 'open', 'closed', 'all'")
	if per_page < 1 or per_page > 100:
		raise ValueError("per_page must be between 1 and 100")

	token = token or os.getenv("GITHUB_TOKEN")
	headers = _build_headers(token)

	base_url = f"{GITHUB_API_BASE}/repos/{urllib.parse.quote(org)}/{urllib.parse.quote(repo)}/pulls"
	params = {"state": state, "per_page": str(per_page)}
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
					raise GitHubAPIError(f"GitHub API error {status}: {body[:200]}")
				data = json.loads(body)
				if not isinstance(data, list):
					raise GitHubAPIError("Expected list response for pulls endpoint")
				for pr in data:
					if simplified:
						all_items.append(
							{
								"number": pr.get("number"),
								"title": pr.get("title"),
								"state": pr.get("state"),
								"created_at": pr.get("created_at"),
								"updated_at": pr.get("updated_at"),
								"closed_at": pr.get("closed_at"),
								"merged_at": pr.get("merged_at"),
								"html_url": pr.get("html_url"),
								"user": (pr.get("user") or {}).get("login"),
								"assignees": [a.get("login") for a in (pr.get("assignees") or [])],
								"labels": [lbl.get("name") for lbl in (pr.get("labels") or [])],
								"draft": pr.get("draft", False),
								"body": pr.get("body"),
							}
						)
					else:
						all_items.append(pr)

				link_map = _parse_link_header(resp.headers.get("Link"))
				url = link_map.get("next")
		except urllib.error.HTTPError as e:
			if e.code == 404:
				raise GitHubAPIError("Repository not found or inaccessible") from e
			raise GitHubAPIError(f"GitHub API HTTPError {e.code}: {e.read().decode('utf-8', 'ignore')}") from e
		except urllib.error.URLError as e:
			raise GitHubAPIError(f"Network error contacting GitHub: {e}") from e

		page_count += 1
		if max_pages and page_count >= max_pages:
			break
		if url and delay_between_pages:
			time.sleep(delay_between_pages)

	return all_items


@tool
def assign_issue(
	org: Annotated[str, "The GitHub organization or owner name"],
	repo: Annotated[str, "The repository name"],
	issue_number: Annotated[int, "Issue number to assign"],
	assignees: Annotated[Optional[str | Iterable[str]], "Username or iterable of usernames to assign"],
	token: Annotated[Optional[str], "GitHub Personal Access Token"] = None,
) -> Dict[str, Any]:
	"""Assign one or more users to an issue.

	Returns the JSON response from GitHub (the issue object) on success.
	Requires authentication.
	"""
	token = token or os.getenv("GITHUB_TOKEN")
	if not token:
		raise ValueError("assign_issue requires a GitHub token via parameter or GITHUB_TOKEN env var")
	headers = _build_headers(token)
	url = f"{GITHUB_API_BASE}/repos/{urllib.parse.quote(org)}/{urllib.parse.quote(repo)}/issues/{issue_number}/assignees"

	if assignees is None:
		payload = {"assignees": []}
	elif isinstance(assignees, str):
		payload = {"assignees": [assignees]}
	else:
		payload = {"assignees": list(assignees)}

	data = json.dumps(payload).encode("utf-8")
	req = urllib.request.Request(url, data=data, headers={**headers, "Content-Type": "application/json"}, method="POST")
	try:
		with urllib.request.urlopen(req) as resp:
			body = resp.read().decode("utf-8")
			return json.loads(body)
	except urllib.error.HTTPError as e:
		raise GitHubAPIError(f"GitHub API HTTPError {e.code}: {e.read().decode('utf-8', 'ignore')}") from e
	except urllib.error.URLError as e:
		raise GitHubAPIError(f"Network error contacting GitHub: {e}") from e


@tool
def create_issue(
	org: Annotated[str, "The GitHub organization or owner name"],
	repo: Annotated[str, "The repository name"],
	title: Annotated[str, "Issue title"],
	body: Annotated[Optional[str], "Issue body / description"] = None,
	assignees: Annotated[Optional[str | Iterable[str]], "Assignee or list of assignees"] = None,
	labels: Annotated[Optional[str | Iterable[str]], "Label or list of labels"] = None,
	token: Annotated[Optional[str], "GitHub Personal Access Token"] = None,
) -> Dict[str, Any]:
	"""Create an issue in the given repository.

	Returns the created issue JSON object. Requires authentication.
	"""
	token = token or os.getenv("GITHUB_TOKEN")
	if not token:
		raise ValueError("create_issue requires a GitHub token via parameter or GITHUB_TOKEN env var")
	headers = _build_headers(token)
	url = f"{GITHUB_API_BASE}/repos/{urllib.parse.quote(org)}/{urllib.parse.quote(repo)}/issues"

	payload: Dict[str, Any] = {"title": title}
	if body is not None:
		payload["body"] = body
	if assignees is not None:
		if isinstance(assignees, str):
			payload["assignees"] = [assignees]
		else:
			payload["assignees"] = list(assignees)
	if labels is not None:
		if isinstance(labels, str):
			payload["labels"] = [labels]
		else:
			payload["labels"] = list(labels)

	data = json.dumps(payload).encode("utf-8")
	req = urllib.request.Request(url, data=data, headers={**headers, "Content-Type": "application/json"}, method="POST")
	try:
		with urllib.request.urlopen(req) as resp:
			body = resp.read().decode("utf-8")
			return json.loads(body)
	except urllib.error.HTTPError as e:
		raise GitHubAPIError(f"GitHub API HTTPError {e.code}: {e.read().decode('utf-8', 'ignore')}") from e
	except urllib.error.URLError as e:
		raise GitHubAPIError(f"Network error contacting GitHub: {e}") from e


# Export the new helpers
__all__ = ["list_repo_issues", "list_repo_pull_requests", "assign_issue", "create_issue", "GitHubAPIError"]

