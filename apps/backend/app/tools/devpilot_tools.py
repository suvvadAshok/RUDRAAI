from app.services.devpilot_service import devpilot_service
from app.tools.registry import tool_registry


@tool_registry.register(
    name="build_test_and_deploy_code",
    description=(
        "Autonomous Software Engineer (DevPilot): Writes code for any requested feature, script, API, or app, "
        "automatically installs missing pip requirements, runs syntax and execution tests, auto-heals errors, "
        "asks the user immediately if a requirement/key is missing, and optionally deploys to Git/Cloud."
    ),
)
def build_test_and_deploy_code(
    task_description: str,
    project_name: str = "",
    auto_deploy: bool = False,
) -> dict:
    return devpilot_service.build_test_and_deploy(
        task_description=task_description,
        project_name=project_name,
        auto_deploy=auto_deploy,
    )


@tool_registry.register(
    name="write_or_edit_code_file",
    description="Creates or updates a code file at the specified relative workspace path and verifies Python syntax.",
)
def write_or_edit_code_file(
    relative_path: str,
    content: str,
    run_test: bool = True,
) -> dict:
    return devpilot_service.write_or_edit_file(
        relative_path=relative_path,
        content=content,
        run_test=run_test,
    )


@tool_registry.register(
    name="deploy_workspace_to_cloud",
    description="Commits and deploys the latest tested workspace changes to GitHub / Hugging Face Cloud.",
)
def deploy_workspace_to_cloud(commit_message: str = "Automated deployment from RUDRA Phone Command") -> dict:
    ok, msg = devpilot_service.deploy_changes(commit_message=commit_message)
    return {"success": ok, "message": msg}

