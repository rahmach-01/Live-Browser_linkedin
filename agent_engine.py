from typing import TypedDict, Annotated, List, Union
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage
from langgraph.graph import StateGraph, END
import json


import os
from dotenv import load_dotenv

load_dotenv()

try:
    llm = ChatOpenAI(
        model= os.getenv("LITELLM_MODEL"),  # as defined in config.yaml
        api_key=os.getenv("LITELLM_API_KEY"),
        base_url= os.getenv("BASE_URL_LITELLM"),
        temperature=0.4    )
    print("✓ LLM client configured successfully")
except Exception as e:
    print(f"✗ Failed to configure LLM: {e}")
    llm = None



class AgentState(TypedDict):
    messages: List[BaseMessage]
    screenshot: str  # base64
    url: str
    last_action: str
    status: str

class BrowserAgent:
    def __init__(self, model_name="gemini-2.5-flash"):
        #self.llm = ChatGoogleGenerativeAI(model=model_name)
        self.llm = llm
        graph = StateGraph(AgentState)
        
        graph.add_node("think", self.think)
        
        graph.set_entry_point("think")
        graph.add_edge("think", END)
        
        self.workflow = graph.compile()

    async def think(self, state: AgentState):
        recent = state.get("recent_actions") or []
        recent_str = ", ".join(recent[-8:]) if recent else "none"
        prompt = """
        You are a web agent. Analyze the current browser screenshot and decide the next step to fulfill the user request.

        User Request: {user_request}
        Current URL: {url}
        Last Action: {last_action}
        Recent actions (in order): {recent_actions}

        Rules:
        - Do NOT repeat the same action more than 3 times in a row. If you have already scrolled 2–3 times and still do not see the requested info, try clicking a visible section (e.g. "About", "Experience", "Education") or finish with what you can see.
        - For LinkedIn/profiles: look for section links or headings like "About", "Experience", "Education". Prefer clicking a section to jump there instead of scrolling endlessly.
        - When you have found the requested information (or scrolled enough and can summarize), use "finish" with the answer.

        Available Actions (respond with JSON only):
        - {{"action": "navigate", "url": "..."}}
        - {{"action": "click", "selector": "..."}}
        - {{"action": "type", "selector": "...", "text": "..."}}
        - {{"action": "scroll", "direction": "down/up"}}
        - {{"action": "finish", "answer": "..."}}

        If you are finished, use 'finish'.
        """
        
        # In a real implementation, we'd include the screenshot in the message content
        # For this demo, we'll format a multi-modal message
        user_request = next((m.content for m in state['messages'] if isinstance(m, HumanMessage)), "")
        
        image_part = {
            "type": "image_url",
            "image_url": {"url": f"data:image/png;base64,{state['screenshot']}"}
        }
        text_part = {
            "type": "text",
            "text": prompt.format(
                user_request=user_request,
                url=state["url"],
                last_action=state["last_action"],
                recent_actions=recent_str,
            )
        }
        
        message = HumanMessage(content=[text_part, image_part])
        response = await self.llm.ainvoke([message])
        
        # Parse action
        try:
            # Simple cleaning for common LLM markdown output
            content = response.content.replace("```json", "").replace("```", "").strip()
            action_data = json.loads(content)
        except:
            action_data = {"action": "finish", "answer": f"Error parsing AI response: {response.content}"}
            
        return {
            "messages": state['messages'] + [response],
            "last_action": json.dumps(action_data),
            "status": "thinking" if action_data['action'] != "finish" else "finished"
        }

    def should_continue(self, state: AgentState):
        if state['status'] == "finished":
            return "end"
        return "continue"

    async def act(self, state: AgentState):
        # The actual execution happens in the UI loop or a shared manager
        # In this graph, we just mark it as ready to act
        return {"status": "acting"}
