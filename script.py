import os
import json
import getpass
import re
from datetime import datetime
from typing import Annotated
from dotenv import load_dotenv
from typing_extensions import TypedDict
from langchain_tavily import TavilySearch
from langchain_core.messages import ToolMessage
from langgraph.graph.message import add_messages
from langchain.chat_models import init_chat_model
from langgraph.graph import StateGraph, START, END
from langgraph.prebuilt import tools_condition

load_dotenv()

if not os.environ.get("TAVILY_API_KEY"):
    os.environ["TAVILY_API_KEY"] = getpass.getpass("Tavily API key:\n")

tavily_search_tool = TavilySearch(
    max_results=5,
    topic="general",
)

class State(TypedDict):
    messages: Annotated[list, add_messages]
    current_loop: int
    user_topic: str
    research_results: list
    selected_ideas: list
    final_content: str

graph_builder = StateGraph(State)

os.environ["GOOGLE_API_KEY"] = os.getenv("GOOGLE_API_KEY") or "default_api_key"

llm = init_chat_model("gemini-2.5-flash-lite", model_provider="google_genai")

tool = TavilySearch(max_results=2)
tools = [tool]

llm_with_tools = llm.bind_tools(tools)

def initial_topic_search(state: State):
    """Loop 1: Make query based on given topic"""
    topic = state.get("user_topic", "")
    
    # Create focused search query for the topic
    search_query = f"comprehensive overview {topic} current trends applications projects 2024 2025"
    
    # Use the search tool directly
    search_result = tool.invoke({"query": search_query})
    
    # Format results for the chatbot
    formatted_results = format_search_results(search_result)
    
    # Ask chatbot to analyze and extract key areas
    analysis_prompt = f"""Based on the search results about {topic}, please:
1. Identify 5-7 key areas or subcategories within {topic}
2. Highlight current trends and emerging technologies
3. Suggest interesting project directions

Search Results:
{formatted_results}

Please provide a structured analysis focusing on actionable project areas."""

    messages = [{"role": "user", "content": analysis_prompt}]
    response = llm.invoke(messages)
    
    return {
        "messages": [response],
        "current_loop": 1,
        "research_results": [formatted_results]
    }

def fresh_ideas_search(state: State):
    """Loop 2: Get result, based on it look for fresh and interesting ideas"""
    previous_analysis = state["messages"][-1].content
    topic = state.get("user_topic", "")
    
    # Extract key areas from previous analysis to search for innovative ideas
    search_queries = [
        f"{topic} innovative projects 2024 2025 cutting edge",
        f"{topic} startup ideas emerging technologies",
        f"{topic} research projects academic industry applications"
    ]
    
    all_results = []
    for query in search_queries:
        result = tool.invoke({"query": query})
        all_results.append(format_search_results(result))
    
    # Combine all search results
    combined_results = "\n\n--- SEARCH BATCH ---\n\n".join(all_results)
    
    # Ask chatbot to generate fresh project ideas
    ideas_prompt = f"""Based on the previous analysis and new search results, please:
1. Generate 8-10 specific, innovative project ideas in {topic}
2. Each idea should be unique and implementable
3. Include difficulty level (Beginner/Intermediate/Advanced)
4. Mention key technologies/tools needed

Previous Analysis:
{previous_analysis}

New Search Results:
{combined_results}

Format as numbered list with clear project descriptions."""

    messages = [{"role": "user", "content": ideas_prompt}]
    response = llm.invoke(messages)
    
    return {
        "messages": state["messages"] + [response],
        "current_loop": 2,
        "research_results": state.get("research_results", []) + all_results
    }

def user_choice_handler(state: State):
    """Loop 3: Get user choice, based on it do deep research"""
    project_ideas = state["messages"][-1].content
    
    print("\n" + "="*50)
    print("PROJECT IDEAS GENERATED")
    print("="*50)
    print(project_ideas)
    print("="*50)
    
    # Get user selection
    user_choice = input("\nWhich project idea(s) interest you most? (Enter numbers or keywords): ")
    
    if not user_choice.strip():
        user_choice = "1"  # Default to first option
    
    print(f"\nYou selected: {user_choice}, diving deeper...\n")

    # Deep research based on user choice
    deep_search_query = f"{state.get('user_topic', '')} {user_choice} detailed implementation guide tutorial resources"
    deep_result = tool.invoke({"query": deep_search_query})
    deep_formatted = format_search_results(deep_result)
    
    # Generate detailed implementation guide
    detail_prompt = f"""Based on the user's interest in: {user_choice}

From these project ideas:
{project_ideas}

And additional research:
{deep_formatted}

Please provide a comprehensive project plan including:
1. Detailed project description
2. Required technologies and tools
3. Step-by-step implementation approach
4. Potential challenges and solutions
5. Resources and learning materials
6. Timeline estimation

Make it actionable and detailed."""

    messages = [{"role": "user", "content": detail_prompt}]
    response = llm.invoke(messages)
    
    return {
        "messages": state["messages"] + [response],
        "current_loop": 3,
        "selected_ideas": [user_choice],
        "research_results": state.get("research_results", []) + [deep_formatted]
    }

def write_to_file(state: State):
    """Loop 4: Write to file"""
    final_content = state["messages"][-1].content
    topic = state.get("user_topic", "")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = build_safe_filename(topic, timestamp)
    
    # Create comprehensive markdown file
    full_content = f"""# Project Research: {state.get('user_topic', 'Unknown Topic')}

## Generated on: {os.popen('date /t').read().strip() if os.name == 'nt' else os.popen('date').read().strip()}

## Research Summary
This document contains comprehensive research and project ideas for {state.get('user_topic', '')}.

## User Selection
Selected project focus: {', '.join(state.get('selected_ideas', ['None']))}

## Detailed Project Plan
{final_content}

## Additional Research References
"""
    
    for i, result in enumerate(state.get("research_results", []), 1):
        full_content += f"\n### Research Batch {i}\n{result}\n"
    
    # Write to file
    try:
        with open(filename, 'w', encoding='utf-8') as f:
            f.write(full_content)
    except OSError:
        # Fallback filename for any platform/path constraints.
        fallback_filename = f"project_research_{timestamp}.md"
        with open(fallback_filename, 'w', encoding='utf-8') as f:
            f.write(full_content)
        filename = fallback_filename
    
    print(f"\nResearch saved to: {filename}")
    print(f"File contains {len(full_content)} characters of detailed research")
    
    return {
        "messages": state["messages"],
        "final_content": full_content,
        "current_loop": 4
    }

def format_search_results(results):
    """Helper function to format search results"""
    if not results or 'results' not in results:
        return "No search results found."
    
    formatted = ""
    for i, result in enumerate(results['results'][:3], 1):
        formatted += f"{i}. **{result.get('title', 'No title')}**\n"
        formatted += f"   URL: {result.get('url', 'No URL')}\n"
        formatted += f"   Content: {result.get('content', 'No content')[:400]}...\n\n"
    
    return formatted


def build_safe_filename(topic: str, timestamp: str) -> str:
    """Build a cross-platform safe filename from a topic."""
    cleaned = re.sub(r"\s+", "_", topic.strip())
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")

    if not cleaned:
        cleaned = "topic"

    # Keep room for prefix, timestamp and extension to avoid long-path issues.
    cleaned = cleaned[:60]

    return f"project_research_{cleaned}_{timestamp}.md"

graph_builder.add_node("initial_search", initial_topic_search)
graph_builder.add_node("ideas_search", fresh_ideas_search)
graph_builder.add_node("deep_research", user_choice_handler)
graph_builder.add_node("write_file", write_to_file)

# Create the sequential workflow as per the diagram
graph_builder.add_edge(START, "initial_search")
graph_builder.add_edge("initial_search", "ideas_search")
graph_builder.add_edge("ideas_search", "deep_research")
graph_builder.add_edge("deep_research", "write_file")
graph_builder.add_edge("write_file", END)


graph = graph_builder.compile()

def run_research_workflow(topic: str):
    """Run the complete 4-loop research workflow"""
    print(f"\nStarting comprehensive research on: {topic}")
    print("This will go through 4 phases:")
    print("   1. Initial topic research")
    print("   2. Generate fresh project ideas") 
    print("   3. Deep dive based on your choice")
    print("   4. Save complete research to file")
    print("-" * 50)
    
    # Initialize state
    initial_state = {
        "messages": [],
        "current_loop": 0,
        "user_topic": topic,
        "research_results": [],
        "selected_ideas": [],
        "final_content": ""
    }
    
    # Run the workflow
    try:
        for event in graph.stream(initial_state):
            for node_name, value in event.items():
                current_loop = value.get("current_loop", 0)
                print(f"\nCompleted Phase {current_loop}")
                
                # Print progress updates
                if node_name == "initial_search":
                    print("Initial research completed - analyzing topic areas...")
                elif node_name == "ideas_search":
                    print("Fresh ideas generated - preparing for your selection...")
                elif node_name == "deep_research":
                    print("Deep research completed - preparing final document...")
                elif node_name == "write_file":
                    print("Research saved to file!")

        print("\nComplete research workflow finished!")

    except Exception as e:
        print(f"Error during research: {e}")


def main():
    print("Advanced Research Assistant")
    print("=" * 40)
    print("This tool will conduct comprehensive research in 4 phases:")
    print("1. Topic analysis  2. Idea generation  3. Deep research  4. File export")
    print()
    
    while True:
        try:
            user_input = input("Enter research topic (or 'quit' to exit): ").strip()
            if user_input.lower() in ["quit", "exit", "q", ""]:
                print("Goodbye!")
                break
                
            if len(user_input) < 2:
                print("Please enter a valid research topic.")
                continue
                
            run_research_workflow(user_input)
            
            print("\n" + "="*50)
            continue_research = input("Research another topic? (y/n): ").strip().lower()
            if continue_research not in ['y', 'yes']:
                break
                
        except KeyboardInterrupt:
            print("\nGoodbye!")
            break
        except Exception as e:
            print(f"Error: {e}")
            continue

if __name__ == "__main__":
    main()