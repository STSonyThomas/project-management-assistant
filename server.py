import os
import asyncio
import time
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List
from main import run_agent
import discord
from dotenv import load_dotenv
from utils.db import add_document, get_document,update_document
from utils.helper_agents import summarize_conversation_with_gemini
import json
from portia import PlanRun
load_dotenv()
TOKEN = os.getenv("DISCORD_BOT_TOKEN")

# ----- Session state for human-in-the-loop clarifications -----
@dataclass
class Session:
    created_ts: float
    user_id: int                   # who initiated
    parent_channel_id: int         # where mention happened
    agent_context: Dict[str, Any]  # whatever your agent needs (tools state, interim vars)
    awaiting_human: bool = False   # are we waiting for a reply?
    pending_question: Optional[str] = None

SESSIONS: Dict[int, Session] = {}  # key = thread_id

# ----- Discord client & intents -----
intents = discord.Intents.default()
intents.message_content = True
intents.guilds = True
intents.messages = True

class Bot(discord.Client):
    async def on_ready(self):
        print(f"✅ Logged in as {self.user} (id={self.user.id})")

    async def on_message(self, message: discord.Message):
        # Ignore self
        if message.author == self.user:
            return

        # 1) If a message mentions the bot, start/continue an agent run from that context
        if self.user in message.mentions:
            await self._handle_mention(message)
            return

        # 2) If message arrives inside a thread we're tracking, treat it as a clarification response
        if isinstance(message.channel, discord.Thread):
            thread_id = message.channel.id
            if thread_id in SESSIONS and SESSIONS[thread_id].awaiting_human:
                await self._handle_thread_reply(message, thread_id)
                return

    # ----------------- Mention entrypoint -----------------
    async def _handle_mention(self, message: discord.Message):
        # Clean content (remove mentions)
        user_text = message.clean_content
        for m in message.mentions:
            user_text = user_text.replace(m.mention, "").strip()

        await self._typing(message.channel)
        # Kick off agent
        agent_result = await run_agent(user_text, user_id=message.author.id, channel_id=message.channel.id, context=None)
        print(f"Agent result: {agent_result}")
        if agent_result["type"] == "final":
            print(f"Final message to be sent is:{agent_result["content"]}")
            await message.channel.send(agent_result["content"])
            return

        if agent_result["type"] == "clarify":
            # Create a thread for the clarification dialog
            thread_name = _truncate(f"Clarification: {agent_result['question']}", 90)
            # Create a public thread attached to the original message
            thread = await message.create_thread(
                name=thread_name,
                auto_archive_duration=60  # minutes; adjust to taste
            )
            # Save session state keyed by thread.id
            SESSIONS[thread.id] = Session(
                created_ts=time.time(),
                user_id=message.author.id,
                parent_channel_id=message.channel.id,
                agent_context=agent_result.get("state", {}),
                awaiting_human=True,
                pending_question=agent_result["question"]
            )
            add_document(
                userId=message.author.id,
                channelId=message.channel.id,
                threadId=thread.id,
                content=agent_result['state'],
                state="pending"
            )
            # Ask the question
            await thread.send(f"@{message.author.display_name} {agent_result['content']}\n\n(Reply in this thread.)")
            return

    # --------------- Thread reply handling ----------------
    async def _handle_thread_reply(self, message: discord.Message, thread_id: int):
        sess = SESSIONS[thread_id]
        # Ignore other users if you want a single human-of-record
        # (or accept anyone in the thread—your choice)
        if message.author.bot:
            return
        thread:discord.Thread = message.channel  # type: ignore
        window_msgs = await fetch_thread_window_as_string(thread, limit=10)
        retrieved_doc = get_document(
            userId=message.author.id,
            channelId=sess.parent_channel_id,
            threadId=thread_id
        )
        print(f"Retrieval metadata:{message.author.id},{message.channel.id},{thread_id}")
        print(f"The retrieved document is:{retrieved_doc}")
        context = json.loads(retrieved_doc["content"])
        context:PlanRun = PlanRun.model_validate(context)
        await self._typing(message.channel)
        user_clarification = message.clean_content
        clarification_options = summarize_conversation_with_gemini(window_msgs)
        if clarification_options["mode"] == "qa" and clarification_options["list_options"]:
            agent_result = await run_agent(
                user_text=clarification_options["list_options"],
                user_id=message.author.id,
                channel_id=thread_id,  # treat the thread as the channel for continuation
                context=context
            )
        else: # TODO: Sumamrization of entire conversation  
        # Continue agent with prior context + new clarification
            agent_result = await run_agent(
                user_text=clarification_options["response"] or user_clarification,
                user_id=message.author.id,
                channel_id=thread_id,  # treat the thread as the channel for continuation
                context=context
            )

        if agent_result["type"] == "final":
            await message.channel.send(agent_result["content"])
            # Mark session complete (you could keep it if there’s a follow-up)
            sess.awaiting_human = False
            update_document(
                userId=message.author.id,
                channelId=message.channel.id,
                threadId=thread_id,
                state="closed",
                content=agent_result["content"]
            )
            # optionally: del SESSIONS[thread_id]
            return

        if agent_result["type"] == "clarify":
            # Still need more info: update question & remain in the same thread
            sess.awaiting_human = True
            sess.pending_question = agent_result["question"]
            sess.agent_context = agent_result.get("state", sess.agent_context)
            await message.channel.send(f"{agent_result['content']}")
            return

    # --------------- Utilities ----------------
    async def _typing(self, channel: discord.abc.Messageable):
        try:
            async with channel.typing():
                await asyncio.sleep(0.2)
        except:
            pass

client = Bot(intents=intents)

# ----------------------- Agent stub -----------------------
# async def run_agent(user_text: str, user_id: int, channel_id: int, context: Optional[Dict[str, Any]]) -> Dict[str, Any]:
#     """
#     Replace this with your real agent.
#     Return shape:
#       {"type": "final", "content": "..."}                   # ready to answer
#       {"type": "clarify", "question": "...", "agent_context": {...}}  # needs human
#     """
#     # DEMO behavior:
#     # - If user says "clarify", ask a question.
#     # - Else, produce a final answer.
#     lowered = user_text.lower()
#     if "clarify" in lowered or "need more" in lowered or "?" not in lowered and len(lowered) < 4:
#         return {
#             "type": "clarify",
#             "question": "Could you specify the environment (Windows/Linux/Mac) or provide an example?",
#             "agent_context": {"prev": (context or {}), "note": "waiting_for_env"}
#         }
#     else:
#         # You can call an LLM with tools here; keep/merge context as needed
#         answer = f"Final answer based on your input: `{user_text}`"
#         return {"type": "final", "content": answer}

# ------------------- Send to thread by ID -------------------
async def send_to_thread(bot: Bot, thread_id: int, content: str):
    """You can call this from jobs/cron to push updates into a known thread."""
    thread = bot.get_channel(thread_id)
    if thread is None:
        # Fetch if not cached (requires bot to share the guild and have perms)
        thread = await bot.fetch_channel(thread_id)
    if isinstance(thread, discord.Thread):
        await thread.send(content)
    else:
        raise ValueError("Provided ID is not a thread.")

# ------------------- Helpers -------------------
def _truncate(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"

async def fetch_thread_window_as_string(thread: discord.Thread, limit: int = 10) -> str:
    """Return last `limit` messages in the thread as one big string of form:
       user:<...>\n bot:<...>\n ...
    """
    msgs: List[discord.Message] = []
    async for m in thread.history(limit=limit, oldest_first=False):
        msgs.append(m)

    msgs = list(reversed(msgs))  # chronological order (oldest -> newest)

    lines = []
    for m in msgs:
        role = "bot" if m.author.bot else "user"
        content = m.content.strip().replace("\n", " ")
        lines.append(f"{role}: {content}")
    return "\n".join(lines)

# ------------------- Entrypoint -------------------
if __name__ == "__main__":
    client.run(TOKEN)
