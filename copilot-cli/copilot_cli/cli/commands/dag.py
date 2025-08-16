"""DAG explanation command implementation."""

import ast
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax

from copilot_cli.llm.ollama_client import OllamaClient
from copilot_cli.utils.file_utils import parse_python_file, validate_file_exists
from prompts.dag_explanation import DAG_EXPLANATION_PROMPT, DAG_DEBUG_PROMPT

console = Console()


def extract_dag_info(python_code: str) -> Dict[str, Any]:
    """Extract DAG information from Python code using AST.
    
    Args:
        python_code: Python code as string
        
    Returns:
        Dictionary with extracted DAG information
    """
    try:
        tree = ast.parse(python_code)
        
        dag_info = {
            "dag_name": None,
            "schedule_interval": None,
            "tasks": [],
            "dependencies": [],
            "retries": None,
            "start_date": None,
            "tags": [],
            "description": None,
        }
        
        for node in ast.walk(tree):
            # Look for DAG instantiation
            if isinstance(node, ast.Call):
                if hasattr(node.func, 'id') and node.func.id == 'DAG':
                    # Check positional arguments (first argument is usually dag_id)
                    if len(node.args) > 0:
                        try:
                            dag_info["dag_name"] = ast.literal_eval(node.args[0])
                        except:
                            if hasattr(node.args[0], 'id'):
                                dag_info["dag_name"] = node.args[0].id
                            elif hasattr(node.args[0], 'value'):
                                dag_info["dag_name"] = node.args[0].value
                            else:
                                dag_info["dag_name"] = str(node.args[0])
                    
                    # Check keyword arguments
                    for keyword in node.keywords:
                        if keyword.arg == 'dag_id':
                            try:
                                dag_info["dag_name"] = ast.literal_eval(keyword.value)
                            except:
                                if hasattr(keyword.value, 'id'):
                                    dag_info["dag_name"] = keyword.value.id
                                elif hasattr(keyword.value, 'value'):
                                    dag_info["dag_name"] = keyword.value.value
                                else:
                                    dag_info["dag_name"] = str(keyword.value)
                        elif keyword.arg == 'schedule_interval':
                            try:
                                dag_info["schedule_interval"] = ast.literal_eval(keyword.value)
                            except:
                                dag_info["schedule_interval"] = str(keyword.value)
                        elif keyword.arg == 'description':
                            try:
                                dag_info["description"] = ast.literal_eval(keyword.value)
                            except:
                                dag_info["description"] = str(keyword.value)
                        elif keyword.arg == 'tags':
                            try:
                                dag_info["tags"] = ast.literal_eval(keyword.value)
                            except:
                                dag_info["tags"] = []
                        elif keyword.arg == 'start_date':
                            dag_info["start_date"] = str(keyword.value)
                        elif keyword.arg == 'retries':
                            try:
                                dag_info["retries"] = ast.literal_eval(keyword.value)
                            except:
                                dag_info["retries"] = None
            
            # Look for task definitions
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id.endswith('_task'):
                        task_name = target.id.replace('_task', '')
                        dag_info["tasks"].append(task_name)
            
            # Look for dependencies (>> operator)
            elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.RShift):
                if isinstance(node.left, ast.Name) and isinstance(node.right, ast.Name):
                    dag_info["dependencies"].append({
                        "from": node.left.id,
                        "to": node.right.id
                    })
        
        return dag_info
        
    except Exception as e:
        console.print(f"[yellow]Warning: Could not parse DAG structure: {e}[/yellow]")
        return {
            "dag_name": "unknown",
            "schedule_interval": "unknown",
            "tasks": [],
            "dependencies": [],
            "retries": None,
            "start_date": None,
            "tags": [],
            "description": None,
        }


def explain_dag(
    dag_file: str,
    output: str = "rich",
    debug: bool = False,
) -> None:
    """Explain Airflow DAGs using AI analysis.
    
    Args:
        dag_file: Path to the DAG file to explain
        output: Output format (rich/json)
        debug: Enable debug mode for more detailed analysis
    """
    try:
        # Validate file exists
        if not validate_file_exists(dag_file):
            console.print(f"[red]Error: File not found: {dag_file}[/red]")
            raise typer.Exit(1)
        
        # Parse Python file
        console.print(f"[blue]Parsing DAG file: {dag_file}[/blue]")
        python_content = parse_python_file(dag_file)
        
        # Extract DAG information
        console.print("[blue]Extracting DAG structure...[/blue]")
        dag_info = extract_dag_info(python_content)
        
        # Initialize Ollama client
        console.print("[blue]Initializing AI model...[/blue]")
        client = OllamaClient()
        
        # Check if Ollama is available
        if not client.health_check():
            console.print(Panel.fit(
                "[red]Ollama is not running or not accessible![/red]\n\n"
                "Please ensure:\n"
                "1. Ollama is installed: https://ollama.ai\n"
                "2. Ollama service is running\n"
                "3. Required models are pulled:\n"
                "   • ollama pull codellama:7b\n"
                "   • ollama pull mistral:7b",
                title="Ollama Connection Error"
            ))
            raise typer.Exit(1)
        
        # Select prompt based on mode
        if debug:
            prompt_template = DAG_DEBUG_PROMPT
            console.print("[green]Debugging DAG...[/green]")
        else:
            prompt_template = DAG_EXPLANATION_PROMPT
            console.print("[green]Explaining DAG...[/green]")
        
        # Format prompt with DAG content and extracted info
        dag_context = f"""
DAG Information:
- Name: {dag_info['dag_name']}
- Schedule: {dag_info['schedule_interval']}
- Tasks: {', '.join(dag_info['tasks'])}
- Dependencies: {dag_info['dependencies']}
- Retries: {dag_info['retries']}
- Tags: {dag_info['tags']}
- Description: {dag_info['description']}
"""
        
        prompt = prompt_template.format(
            dag_code=python_content,
            dag_context=dag_context
        )
        
        # Generate response from LLM
        console.print("[blue]Analyzing with AI...[/blue]")
        response = client.generate(prompt)
        
        # Display results
        if output == "json":
            # JSON output format
            import json
            result = {
                "dag_info": dag_info,
                "analysis": response,
                "file": dag_file,
                "mode": "debug" if debug else "explain"
            }
            console.print(json.dumps(result, indent=2))
        else:
            # Rich output format
            console.print("\n" + "="*80)
            console.print("[bold blue]DAG Analysis Results[/bold blue]")
            console.print("="*80)
            
            # Show DAG info
            console.print("\n[bold yellow]DAG Information:[/bold yellow]")
            info_panel = f"""
Name: {dag_info['dag_name']}
Schedule: {dag_info['schedule_interval']}
Tasks: {len(dag_info['tasks'])} tasks
Dependencies: {len(dag_info['dependencies'])} dependencies
Retries: {dag_info['retries']}
Tags: {', '.join(dag_info['tags']) if dag_info['tags'] else 'None'}
Description: {dag_info['description'] or 'No description'}
"""
            console.print(Panel(info_panel, title="DAG Structure", border_style="yellow"))
            
            # Show AI analysis
            console.print("\n[bold green]AI Analysis:[/bold green]")
            console.print(Panel(response, title="AI Response", border_style="green"))
            
            # Show file info
            console.print(f"\n[dim]File: {dag_file}[/dim]")
            console.print(f"[dim]Mode: {'Debug' if debug else 'Explain'}[/dim]")
    
    except Exception as e:
        console.print(f"[red]Error processing DAG file: {e}[/red]")
        raise typer.Exit(1)


def debug_dag(
    dag_file: str,
    output: str = "rich",
) -> None:
    """Debug Airflow DAGs using AI analysis.
    
    Args:
        dag_file: Path to the DAG file to debug
        output: Output format (rich/json)
    """
    explain_dag(dag_file, output, debug=True)
