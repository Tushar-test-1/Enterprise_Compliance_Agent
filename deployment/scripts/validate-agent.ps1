#!/usr/bin/env pwsh
# Validates that the configured Foundry agent can create a conversation and complete a response.

param(
    [string]$ProjectEndpoint,
    [string]$AgentId
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($ProjectEndpoint)) {
    $ProjectEndpoint = $env:AI_AGENT_ENDPOINT
}
if ([string]::IsNullOrWhiteSpace($ProjectEndpoint)) {
    $ProjectEndpoint = (azd env get-value AI_AGENT_ENDPOINT 2>$null)
}

if ([string]::IsNullOrWhiteSpace($AgentId)) {
    $AgentId = $env:AI_AGENT_ID
}
if ([string]::IsNullOrWhiteSpace($AgentId)) {
    $AgentId = (azd env get-value AI_AGENT_ID 2>$null)
}

if ([string]::IsNullOrWhiteSpace($ProjectEndpoint) -or [string]::IsNullOrWhiteSpace($AgentId)) {
    throw "AI_AGENT_ENDPOINT and AI_AGENT_ID are required."
}

$token = az account get-access-token --resource https://ai.azure.com --query accessToken -o tsv
if (-not $token) {
    throw "Failed to acquire Azure AI Foundry access token."
}

$headers = @{
    Authorization = "Bearer $token"
    "Content-Type" = "application/json"
    "x-ms-user-isolation-key" = "azd-validation"
}

$conversation = Invoke-RestMethod `
    -Uri "$ProjectEndpoint/openai/v1/conversations" `
    -Method Post `
    -Headers $headers `
    -Body (@{ metadata = @{ title = "deployment validation" } } | ConvertTo-Json -Depth 5)

$responseBody = @{
    stream = $false
    conversation = $conversation.id
    input = "Reply with the single word ready."
    user = "azd validation"
    agent_reference = @{
        type = "agent_reference"
        name = $AgentId
    }
} | ConvertTo-Json -Depth 10

$response = Invoke-RestMethod `
    -Uri "$ProjectEndpoint/openai/v1/responses" `
    -Method Post `
    -Headers $headers `
    -Body $responseBody

if (-not $response.id) {
    throw "Agent validation failed: no response id returned."
}

Write-Host "[OK] Agent validation passed for $AgentId" -ForegroundColor Green
