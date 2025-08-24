import requests
import urllib.parse
import os
from dotenv import load_dotenv

load_dotenv()
# Base URL for the GitHub API
GITHUB_API_BASE = "https://api.github.com"

# You need a Personal Access Token (PAT) with 'repo' scope
# It's best practice to store this in an environment variable
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")

def get_org_repos(org: str) -> list:
    """
    Calls the GitHub API to get a list of all repositories for a given organization.

    Args:
        org (str): The name of the GitHub organization.

    Returns:
        list: A list of dictionaries, where each dictionary represents a repository.
    """
    if not GITHUB_TOKEN:
        raise ValueError("GITHUB_TOKEN environment variable not set.")

    all_repos = []
    page = 1
    per_page = 100  # Max value for per_page is 100

    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }
    
    # URL for the API endpoint
    url = f"{GITHUB_API_BASE}/users/{urllib.parse.quote(org)}/repos"

    while True:
        params = {
            "per_page": per_page,
            "page": page
        }
        
        response = requests.get(url, headers=headers, params=params)
        response.raise_for_status()  # Raise an HTTPError for bad responses (4xx or 5xx)

        repos_data = response.json()
        if not repos_data:
            break  # No more repositories to fetch

        all_repos.extend(repos_data)
        page += 1

    return all_repos

# Example Usage:
# Set your GitHub organization name
org_name = "Njan-Sony" 

try:
    repositories = get_org_repos(org_name)
    print(f"Found {len(repositories)} repositories for {org_name}.")
    for repo in repositories:
        print(repo['name'])
except ValueError as e:
    print(e)
except requests.exceptions.HTTPError as e:
    print(f"HTTP Error: {e}")