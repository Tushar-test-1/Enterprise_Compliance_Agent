param location string
param tags object
param resourceToken string
param containerAppsEnvironmentId string
param containerRegistryName string
param aiAgentEndpoint string
param aiAgentId string
param entraSpaClientId string
param entraTenantId string
param webImageName string
param cosmosEndpoint string
param cosmosDatabaseName string
param cosmosContainerName string
param cosmosAccountName string

var abbrs = loadJsonContent('./abbreviations.json')

// Single Container App - serves both frontend and backend
module webApp './core/host/container-app.bicep' = {
  name: 'web-container-app'
  params: {
    name: '${abbrs.appContainerApps}web-${resourceToken}'
    location: location
    tags: union(tags, { 'azd-service-name': 'web' })
    containerAppsEnvironmentId: containerAppsEnvironmentId
    containerRegistryName: containerRegistryName
    containerImage: webImageName
    targetPort: 8080
    env: [
      {
        name: 'APP_ENV'
        value: 'production'
      }
      {
        name: 'APP_PERSISTENCE_PROVIDER'
        value: 'cosmos'
      }
      {
        name: 'AzureAd__ClientId'
        value: entraSpaClientId
      }
      {
        name: 'AzureAd__TenantId'
        value: entraTenantId
      }
      {
        name: 'AzureAd__Audience'
        value: 'api://${entraSpaClientId}'
      }
      {
        name: 'AI_AGENT_ENDPOINT'
        value: aiAgentEndpoint
      }
      {
        name: 'AI_AGENT_ID'
        value: aiAgentId
      }
      {
        name: 'COSMOS_ENDPOINT'
        value: cosmosEndpoint
      }
      {
        name: 'COSMOS_DATABASE_NAME'
        value: cosmosDatabaseName
      }
      {
        name: 'COSMOS_CONVERSATIONS_CONTAINER'
        value: cosmosContainerName
      }
      {
        name: 'COSMOS_ACCOUNT_NAME'
        value: cosmosAccountName
      }
    ]
    enableIngress: true
    external: true
    cpu: '1.0'
    memory: '2Gi'
    minReplicas: 1
    maxReplicas: 3
  }
}

output webEndpoint string = 'https://${webApp.outputs.fqdn}'
output webIdentityPrincipalId string = webApp.outputs.identityPrincipalId
output webAppName string = webApp.outputs.name
