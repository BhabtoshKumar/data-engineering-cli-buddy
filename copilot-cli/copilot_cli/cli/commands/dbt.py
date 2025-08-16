"""dbt model generation command implementation."""

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax

from copilot_cli.llm.ollama_client import OllamaClient
from copilot_cli.utils.file_utils import parse_json_file, parse_yaml_file, validate_file_exists, save_file
from prompts.dbt_generation import DBT_MODEL_GENERATION_PROMPT, DBT_SCHEMA_ANALYSIS_PROMPT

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


def extract_table_name(schema_file: str) -> str:
    """Extract table name from schema file path.
    
    Args:
        schema_file: Path to schema file
        
    Returns:
        Table name
    """
    # Try to extract from filename
    filename = Path(schema_file).stem
    if '_schema' in filename:
        return filename.replace('_schema', '')
    elif '_table' in filename:
        return filename.replace('_table', '')
    else:
        return filename


def generate_dbt_model(
    schema_file: str,
    save: bool = False,
    output: str = "rich",
    model_type: str = "staging",
) -> None:
    """Generate dbt models from schema files.
    
    Args:
        schema_file: Path to the schema file
        save: Save generated files
        output: Output format (rich/json)
        model_type: Type of dbt model (staging/intermediate/mart)
    """
    try:
        # Validate file exists
        if not validate_file_exists(schema_file):
            console.print(f"[red]Error: File not found: {schema_file}[/red]")
            raise typer.Exit(1)
        
        # Parse schema file
        console.print(f"[blue]Parsing schema file: {schema_file}[/blue]")
        schema_data = parse_schema_file(schema_file)
        
        # Extract table name
        table_name = extract_table_name(schema_file)
        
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
        prompt = DBT_MODEL_GENERATION_PROMPT.format(
            schema=schema_str,
            table_name=table_name,
            model_type=model_type
        )
        
        # Generate response from LLM
        console.print("[green]Generating dbt model...[/green]")
        console.print("[blue]Analyzing with AI...[/blue]")
        response = client.generate(prompt)
        
        # Parse response to extract SQL and YAML
        sql_content = None
        yaml_content = None
        documentation = None
        tests = None
        
        # Simple parsing of response sections
        lines = response.split('\n')
        current_section = None
        
        for line in lines:
            if '## dbt Model SQL' in line:
                current_section = 'sql'
                continue
            elif '## dbt Model YAML' in line:
                current_section = 'yaml'
                continue
            elif '## Documentation' in line:
                current_section = 'doc'
                continue
            elif '## Suggested Tests' in line:
                current_section = 'tests'
                continue
            elif line.startswith('##'):
                current_section = None
                continue
            
            if current_section == 'sql' and line.strip():
                if sql_content is None:
                    sql_content = ""
                sql_content += line + '\n'
            elif current_section == 'yaml' and line.strip():
                if yaml_content is None:
                    yaml_content = ""
                yaml_content += line + '\n'
            elif current_section == 'doc' and line.strip():
                if documentation is None:
                    documentation = ""
                documentation += line + '\n'
            elif current_section == 'tests' and line.strip():
                if tests is None:
                    tests = ""
                tests += line + '\n'
        
        # Display results
        if output == "json":
            # JSON output format
            result = {
                "table_name": table_name,
                "model_type": model_type,
                "schema_file": schema_file,
                "sql_model": sql_content,
                "yaml_config": yaml_content,
                "documentation": documentation,
                "tests": tests,
                "full_response": response
            }
            console.print(json.dumps(result, indent=2))
        else:
            # Rich output format
            console.print("\n" + "="*80)
            console.print("[bold blue]dbt Model Generation Results[/bold blue]")
            console.print("="*80)
            
            # Show table info
            console.print(f"\n[bold yellow]Table: {table_name}[/bold yellow]")
            console.print(f"[bold yellow]Model Type: {model_type}[/bold yellow]")
            
            # Show generated SQL
            if sql_content:
                console.print("\n[bold green]Generated SQL Model:[/bold green]")
                syntax = Syntax(sql_content, "sql", theme="monokai")
                console.print(syntax)
            
            # Show generated YAML
            if yaml_content:
                console.print("\n[bold green]Generated YAML Config:[/bold green]")
                syntax = Syntax(yaml_content, "yaml", theme="monokai")
                console.print(syntax)
            
            # Show documentation
            if documentation:
                console.print("\n[bold green]Documentation:[/bold green]")
                console.print(Panel(documentation, title="Model Documentation", border_style="blue"))
            
            # Show tests
            if tests:
                console.print("\n[bold green]Suggested Tests:[/bold green]")
                console.print(Panel(tests, title="Data Quality Tests", border_style="cyan"))
            
            # Show file info
            console.print(f"\n[dim]Schema File: {schema_file}[/dim]")
            
            # Save files if requested
            if save and (sql_content or yaml_content):
                console.print("\n[bold green]Saving generated files...[/bold green]")
                
                # Create models directory
                models_dir = Path("models") / model_type
                models_dir.mkdir(parents=True, exist_ok=True)
                
                # Save SQL file
                if sql_content:
                    sql_file = models_dir / f"{table_name}.sql"
                    save_file(sql_content.strip(), str(sql_file))
                    console.print(f"[green]✓ Saved SQL model: {sql_file}[/green]")
                
                # Save YAML file
                if yaml_content:
                    yaml_file = models_dir / f"{table_name}.yml"
                    save_file(yaml_content.strip(), str(yaml_file))
                    console.print(f"[green]✓ Saved YAML config: {yaml_file}[/green]")
    
    except Exception as e:
        console.print(f"[red]Error generating dbt model: {e}[/red]")
        raise typer.Exit(1)


def analyze_schema(
    schema_file: str,
    output: str = "rich",
) -> None:
    """Analyze schema and suggest dbt model structure.
    
    Args:
        schema_file: Path to the schema file
        output: Output format (rich/json)
    """
    try:
        # Validate file exists
        if not validate_file_exists(schema_file):
            console.print(f"[red]Error: File not found: {schema_file}[/red]")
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
        prompt = DBT_SCHEMA_ANALYSIS_PROMPT.format(schema=schema_str)
        
        # Generate response from LLM
        console.print("[green]Analyzing schema...[/green]")
        console.print("[blue]Analyzing with AI...[/blue]")
        response = client.generate(prompt)
        
        # Display results
        if output == "json":
            # JSON output format
            result = {
                "schema_file": schema_file,
                "analysis": response,
                "schema_data": schema_data
            }
            console.print(json.dumps(result, indent=2))
        else:
            # Rich output format
            console.print("\n" + "="*80)
            console.print("[bold blue]Schema Analysis Results[/bold blue]")
            console.print("="*80)
            
            # Show schema info
            console.print(f"\n[bold yellow]Schema File: {schema_file}[/bold yellow]")
            
            # Show AI analysis
            console.print("\n[bold green]AI Analysis:[/bold green]")
            console.print(Panel(response, title="Schema Analysis", border_style="green"))
    
    except Exception as e:
        console.print(f"[red]Error analyzing schema: {e}[/red]")
        raise typer.Exit(1)

