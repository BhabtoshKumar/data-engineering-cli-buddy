"""Schema comparison command implementation."""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import typer
from deepdiff import DeepDiff
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from copilot_cli.llm.ollama_client import OllamaClient
from copilot_cli.utils.file_utils import parse_json_file, parse_yaml_file, validate_file_exists
from prompts.schema_comparison import SCHEMA_COMPARISON_PROMPT, SCHEMA_VALIDATION_PROMPT

console = Console()


def parse_schema_file(schema_file: str) -> Dict[str, Any]:
    """Parse schema file (JSON or YAML).
    
    Args:
        schema_file: Path to schema file
        
    Returns:
        Parsed schema as dictionary
    """
    file_ext = Path(schema_file).suffix.lower()
    
    if file_ext == '.json':
        return parse_json_file(schema_file)
    elif file_ext in ['.yml', '.yaml']:
        return parse_yaml_file(schema_file)
    else:
        raise ValueError(f"Unsupported schema file format: {file_ext}")


def compare_schemas(
    expected_schema: str,
    actual_schema: str,
    output: str = "rich",
) -> None:
    """Compare schemas and detect drift.
    
    Args:
        expected_schema: Path to expected schema file
        actual_schema: Path to actual schema file
        output: Output format (rich/json)
    """
    try:
        # Validate files exist
        if not validate_file_exists(expected_schema):
            console.print(f"[red]Error: Expected schema file not found: {expected_schema}[/red]")
            raise typer.Exit(1)
        
        if not validate_file_exists(actual_schema):
            console.print(f"[red]Error: Actual schema file not found: {actual_schema}[/red]")
            raise typer.Exit(1)
        
        # Parse schema files
        console.print(f"[blue]Parsing expected schema: {expected_schema}[/blue]")
        expected_data = parse_schema_file(expected_schema)
        
        console.print(f"[blue]Parsing actual schema: {actual_schema}[/blue]")
        actual_data = parse_schema_file(actual_schema)
        
        # Perform structural comparison
        console.print("[blue]Performing structural comparison...[/blue]")
        diff = DeepDiff(expected_data, actual_data, ignore_order=True)
        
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
        
        # Format schemas as strings for prompt
        expected_str = json.dumps(expected_data, indent=2)
        actual_str = json.dumps(actual_data, indent=2)
        
        # Generate prompt
        prompt = SCHEMA_COMPARISON_PROMPT.format(
            expected_schema=expected_str,
            actual_schema=actual_str
        )
        
        # Generate response from LLM
        console.print("[green]Analyzing schema drift...[/green]")
        console.print("[blue]Analyzing with AI...[/blue]")
        response = client.generate(prompt)
        
        # Display results
        if output == "json":
            # JSON output format
            result = {
                "expected_schema": expected_schema,
                "actual_schema": actual_schema,
                "structural_diff": diff.to_dict() if diff else {},
                "ai_analysis": response,
                "has_drift": bool(diff)
            }
            console.print(json.dumps(result, indent=2))
        else:
            # Rich output format
            console.print("\n" + "="*80)
            console.print("[bold blue]Schema Comparison Results[/bold blue]")
            console.print("="*80)
            
            # Show file info
            console.print(f"\n[bold yellow]Expected Schema: {expected_schema}[/bold yellow]")
            console.print(f"[bold yellow]Actual Schema: {actual_schema}[/bold yellow]")
            
            # Show structural differences
            if diff:
                console.print("\n[bold red]Structural Differences Detected:[/bold red]")
                
                # Create table for differences
                table = Table(title="Schema Drift Summary")
                table.add_column("Type", style="cyan")
                table.add_column("Path", style="yellow")
                table.add_column("Expected", style="green")
                table.add_column("Actual", style="red")
                
                for change_type, changes in diff.items():
                    if isinstance(changes, dict):
                        for path, details in changes.items():
                            if isinstance(details, dict):
                                expected_val = details.get('old_value', 'N/A')
                                actual_val = details.get('new_value', 'N/A')
                                table.add_row(change_type, str(path), str(expected_val), str(actual_val))
                            else:
                                table.add_row(change_type, str(path), 'N/A', str(details))
                    else:
                        table.add_row(change_type, 'N/A', 'N/A', str(changes))
                
                console.print(table)
            else:
                console.print("\n[bold green]✓ No structural differences detected[/bold green]")
            
            # Show AI analysis
            console.print("\n[bold green]AI Analysis:[/bold green]")
            console.print(Panel(response, title="Drift Analysis", border_style="green"))
    
    except Exception as e:
        console.print(f"[red]Error comparing schemas: {e}[/red]")
        raise typer.Exit(1)


def validate_schema(
    schema_file: str,
    output: str = "rich",
) -> None:
    """Validate schema and suggest improvements.
    
    Args:
        schema_file: Path to the schema file
        output: Output format (rich/json)
    """
    try:
        # Validate file exists
        if not validate_file_exists(schema_file):
            console.print(f"[red]Error: Schema file not found: {schema_file}[/red]")
            raise typer.Exit(1)
        
        # Parse schema file
        console.print(f"[blue]Parsing schema file: {schema_file}[/blue]")
        schema_data = parse_schema_file(schema_file)
        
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
        
        # Format schema as string for prompt
        schema_str = json.dumps(schema_data, indent=2)
        
        # Generate prompt
        prompt = SCHEMA_VALIDATION_PROMPT.format(schema=schema_str)
        
        # Generate response from LLM
        console.print("[green]Validating schema...[/green]")
        console.print("[blue]Analyzing with AI...[/blue]")
        response = client.generate(prompt)
        
        # Display results
        if output == "json":
            # JSON output format
            result = {
                "schema_file": schema_file,
                "validation": response,
                "schema_data": schema_data
            }
            console.print(json.dumps(result, indent=2))
        else:
            # Rich output format
            console.print("\n" + "="*80)
            console.print("[bold blue]Schema Validation Results[/bold blue]")
            console.print("="*80)
            
            # Show schema info
            console.print(f"\n[bold yellow]Schema File: {schema_file}[/bold yellow]")
            
            # Show AI validation
            console.print("\n[bold green]AI Validation:[/bold green]")
            console.print(Panel(response, title="Schema Validation", border_style="green"))
    
    except Exception as e:
        console.print(f"[red]Error validating schema: {e}[/red]")
        raise typer.Exit(1)

