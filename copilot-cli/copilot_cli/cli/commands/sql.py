"""SQL optimization command implementation."""

import os
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax

from copilot_cli.llm.ollama_client import OllamaClient
from copilot_cli.utils.file_utils import parse_sql_file, validate_file_exists
from prompts.sql_optimization import SQL_OPTIMIZATION_PROMPT, SQL_EXPLAIN_PROMPT

console = Console()


def optimize_sql(
    sql_file: str,
    output: str = "rich",
    explain_only: bool = False,
) -> None:
    """Optimize SQL queries using AI analysis.
    
    Args:
        sql_file: Path to the SQL file to optimize
        output: Output format (rich/json)
        explain_only: Only explain the query, don't optimize
    """
    try:
        # Validate file exists
        if not validate_file_exists(sql_file):
            console.print(f"[red]Error: File not found: {sql_file}[/red]")
            raise typer.Exit(1)
        
        # Parse SQL file
        console.print(f"[blue]Parsing SQL file: {sql_file}[/blue]")
        sql_content = parse_sql_file(sql_file)
        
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
        if explain_only:
            prompt_template = SQL_EXPLAIN_PROMPT
            console.print("[green]Explaining SQL query...[/green]")
        else:
            prompt_template = SQL_OPTIMIZATION_PROMPT
            console.print("[green]Optimizing SQL query...[/green]")
        
        # Format prompt with SQL content
        prompt = prompt_template.format(sql_query=sql_content)
        
        # Generate response from LLM
        console.print("[blue]Analyzing with AI...[/blue]")
        response = client.generate(prompt)
        
        # Display results
        if output == "json":
            # JSON output format
            import json
            result = {
                "original_sql": sql_content,
                "analysis": response,
                "file": sql_file,
                "mode": "explain" if explain_only else "optimize"
            }
            console.print(json.dumps(result, indent=2))
        else:
            # Rich output format
            console.print("\n" + "="*80)
            console.print("[bold blue]SQL Analysis Results[/bold blue]")
            console.print("="*80)
            
            # Show original SQL
            console.print("\n[bold yellow]Original SQL:[/bold yellow]")
            syntax = Syntax(sql_content, "sql", theme="monokai")
            console.print(syntax)
            
            # Show AI analysis
            console.print("\n[bold green]AI Analysis:[/bold green]")
            console.print(Panel(response, title="AI Response", border_style="green"))
            
            # Show file info
            console.print(f"\n[dim]File: {sql_file}[/dim]")
            console.print(f"[dim]Mode: {'Explain' if explain_only else 'Optimize'}[/dim]")
    
    except Exception as e:
        console.print(f"[red]Error processing SQL file: {e}[/red]")
        raise typer.Exit(1)


def explain_sql(
    sql_file: str,
    output: str = "rich",
) -> None:
    """Explain SQL queries using AI analysis.
    
    Args:
        sql_file: Path to the SQL file to explain
        output: Output format (rich/json)
    """
    optimize_sql(sql_file, output, explain_only=True)

