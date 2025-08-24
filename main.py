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
import json
import discord
load_dotenv()

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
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
portia = Portia(config=google_config, tools=myToolRegistry)

async def run_agent(user_text:str|list[str],user_id:str,channel_id:str,context:PlanRun):
    print("Hello from sdlcapp!")
    # Instantiate the Portia application
    # plan = portia.plan("Give me a list of bug labelled issues in the github repo: Njan-Sony/comingsoon-technopreneur")
    # plan_dict = plan.model_dump()
    # print(plan_dict)
    outputs = {
        "content":"",
        "type":"final",
        "state":None,
        "question":None if context else user_text
    }
    run_query = context if context else user_text
    if isinstance(user_text,list):
        ix = 0
        for clarification in context.get_outstanding_clarifications():
            context = portia.resolve_clarification(clarification, user_text[ix], context)
            ix+=1
    if not isinstance(context,str) and isinstance(user_text,list):
        plan_run:PlanRun = await portia.aresume(context)
    else:
        plan_run:PlanRun = await portia.arun(run_query)
    user_clarification_output = []
    if plan_run.state == PlanRunState.NEED_CLARIFICATION:
        outputs["state"] = plan_run.model_dump_json(indent=2)
        # with open("./test/plan_run_clarification_output.json","w") as f:
        #     f.write(plan_run.model_dump_json(indent=2))
    if plan_run.state == PlanRunState.NEED_CLARIFICATION:
        user_clarification_output.append("[Plan and Action Agent] Kindly provide me with the below clarifications\n")
        for clarification in plan_run.get_outstanding_clarifications():
            user_guidance = clarification.user_guidance
            if isinstance(clarification,MultipleChoiceClarification):
                response_back_to_user = f"{user_guidance}:\n\t"
                for option in clarification.options:
                    response_back_to_user+=f"{option}\n\t"
            elif isinstance(clarification,ActionClarification):
                response_back_to_user = f"{user_guidance}:{clarification.action_url or None}"
            elif isinstance(clarification,InputClarification):
                response_back_to_user = f"{user_guidance}"
            elif isinstance(clarification,ValueConfirmationClarification):
                response_back_to_user = f"{user_guidance}"
            user_clarification_output.append(response_back_to_user)
    if user_clarification_output !=[]:
        user_clarification_string = "".join(user_clarification_output)
        outputs["content"] = user_clarification_string
        outputs["type"]="clarify"
        return outputs
    plan_run_dict = plan_run.model_dump()
    plan_run_json = plan_run.model_dump_json(indent=2)
    plan_run_final_output = f"{plan_run_dict["outputs"]["final_output"]["summary"]}"
    outputs["content"] = plan_run_final_output
    outputs["state"] = plan_run_json
    return outputs



    
    # print(plan_run.model_dump_json(indent=2))
    # plan_run_json = plan_run.model_dump()
    # print(type(plan_run_json),plan_run_json["outputs"].keys())
    # with open("./test/plan_run_output.json","w",encoding="utf-8") as f:
    #     f.write(plan_run.model_dump_json(indent=2))


if __name__ == "__main__":
    run_agent()
