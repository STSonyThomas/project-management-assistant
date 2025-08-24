from portia import ToolRegistry, Tool
from .gh_tools import list_repo_issues, list_repo_pull_requests,assign_issue
from .clarification_tools import GitHubIssuesTool

myToolRegistry= ToolRegistry([
    # list_repo_issues(),
    list_repo_pull_requests(),
    assign_issue(),
    GitHubIssuesTool()
])