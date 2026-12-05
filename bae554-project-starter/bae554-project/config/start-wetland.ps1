# Start a fresh wetland session with the skill preloaded and the terminal toolset.
# Hermes includes terminal and process_manage in this built-in toolset.
# This does not change Hermes's global model, tools, or approval settings.
$wetlandProject = Split-Path -Parent $PSScriptRoot
& "$env:LOCALAPPDATA\hermes\bin\hermes.exe" chat --in $wetlandProject --model 'qwen3.5:4b-wetland' --toolsets terminal --skills wetland-performance
