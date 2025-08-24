import os
from dotenv import load_dotenv
from portia import (
    Config,
    LLMProvider,
    Portia,
    example_tool_registry,
    LLMTool,
    PortiaToolRegistry,
    StorageClass,
    PlanRunState,
    MultipleChoiceClarification,
    ActionClarification,
    InputClarification,
    ValueConfirmationClarification
)
from portia.plan_run import PlanRun
from tools import myToolRegistry
from portia.cli import CLIExecutionHooks
import os
import json
load_dotenv()

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
CLARIFICATION_CP_PATH= "D:/Porjects/Hackathon/WeMakeDev/sdlcApp/test/plan_run_clarification_output.json"
# Create a default Portia configuration with LLM provider set to Google GenAI and model set to Gemini 2.0 Flash
google_config = Config.from_default(
    llm_provider=LLMProvider.GOOGLE,
    google_api_key=GOOGLE_API_KEY,
    default_model="google/gemini-2.5-flash",
    planning_model = "google/gemini-2.5-flash",
    default_log_level="DEBUG",
    storage_class=StorageClass.DISK
)
complete_tools_registry = myToolRegistry

def main():
    print("Hello from sdlcapp!")
    portia = Portia(config=google_config, tools=myToolRegistry)
    # Instantiate the Portia application
    # plan = portia.plan("Give me a list of bug labelled issues in the github repo: Njan-Sony/comingsoon-technopreneur")
    # plan_dict = plan.model_dump()
    # print(plan_dict)
    if os.path.exists(CLARIFICATION_CP_PATH):
        with open(CLARIFICATION_CP_PATH, "r") as f:
            clarification_data = json.load(f)
            plan_run:PlanRun = PlanRun.model_validate(clarification_data)
    if plan_run.state == PlanRunState.NEED_CLARIFICATION:
        for clarification in plan_run.get_outstanding_clarifications():
            print(f"{clarification.user_guidance}")
            user_input = input("Please enter a value:\n" +
                               (("\n".join(clarification.options) + "\n") 
                                if isinstance(clarification, MultipleChoiceClarification)
                                else ""))
            plan_run = portia.resolve_clarification(clarification, user_input, plan_run)
    if plan_run and plan_run.state!=PlanRunState.NEED_CLARIFICATION:
        plan_run = portia.resume(plan_run)
    print(plan_run.model_dump_json(indent=2))
    plan_run_json = plan_run.model_dump()
    print(type(plan_run_json),plan_run_json["outputs"].keys())
    with open("./test/plan_run_output_post_clarification.json","w") as f:
        f.write(plan_run.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
