// Maguta public demo on Azure Container Apps.
//
// One Container App runs three containers that share localhost (together 2 vCPU and 4 GiB,
// the largest size a consumption app may have): the web service (port 8000,
// the only one the ingress exposes), Neo4j with the knowledge graph baked into its image and
// Qdrant with the report index baked into its image. It scales to zero when idle (unless
// minReplicas is 1, for review sessions); the first request after that waits for the
// three to start, and the question page wakes the app before it asks. The data is read only and is
// rebuilt by building new data images and redeploying.
//
// The app signs in to Azure OpenAI with its user assigned managed identity (role
// Cognitive Services OpenAI User), pulls images from the registry with the same identity
// (AcrPull) and reads its secrets from Key Vault (Key Vault Secrets User). No key or
// password is stored in the template, the images or the app's configuration.
//
// Deploy in two steps (see infra/deploy.sh): first with deployApp=false to create the
// registry, identity and vault; then build the images; then with deployApp=true.

targetScope = 'resourceGroup'

@description('Region for the new resources. The Azure OpenAI account may be elsewhere.')
param location string = resourceGroup().location

@description('Existing Azure OpenAI (or AI Services) account in this resource group.')
param openAiAccountName string

@description('Its endpoint, e.g. https://<name>.openai.azure.com/')
param openAiEndpoint string

param chatDeployment string = 'chat-mini'
param embeddingDeployment string = 'embed-large'

@description('Tag of the three images in the registry.')
param imageTag string = 'latest'

@description('Create the Container App (false on the first run, before the images exist).')
param deployApp bool = true

@description('Langfuse keys; tracing is off when the secret key is empty.')
param langfusePublicKey string = ''
@secure()
param langfuseSecretKey string = ''
param langfuseHost string = 'https://cloud.langfuse.com'

@description('Neo4j password inside the replica; a new one each deployment is fine.')
@secure()
param neo4jPassword string = newGuid()

@description('An existing Container Apps environment to run in (resource id). Empty: create one. A subscription may allow only one environment; then share it, with location set to its region.')
param existingEnvironmentId string = ''

@description('Subject prefix of the GitHub OIDC tokens allowed to sign in as the CI identity. This repository uses the format with immutable ids, repo:<owner>@<owner id>/<repo>@<repo id>; older ones use repo:<owner>/<repo>.')
param githubSubject string = 'repo:munyaradzi-zhou@58000286/maguta@1476042317'

@description('Questions per day the public demo answers (bounds the model spend).')
param questionsPerDay int = 300

@description('Replicas kept running when idle: 0 scales to zero (the first request waits about a minute for the three containers); 1 keeps the demo warm during review sessions, at the idle rate. infra/review_window.sh switches it without a redeploy.')
@minValue(0)
@maxValue(1)
param minReplicas int = 0

var suffix = uniqueString(resourceGroup().id)
var tags = { project: 'maguta', purpose: 'public demo' }
var roles = {
  acrPull: '7f951dda-4ed3-4680-a7ca-43fe172d538d'
  keyVaultSecretsUser: '4633458b-17de-408a-b874-0445c86b69e6'
  openAiUser: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
}
var tracing = !empty(langfuseSecretKey)
var ownEnvironment = empty(existingEnvironmentId)

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-maguta'
  location: location
  tags: tags
}

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = if (ownEnvironment) {
  name: 'log-maguta'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: 1 }
  }
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: 'crmaguta${suffix}'
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }
}

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: 'kv-maguta-${take(suffix, 13)}'
  location: location
  tags: tags
  properties: {
    tenantId: subscription().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
  }
}

resource neo4jAuth 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: vault
  name: 'neo4j-auth'
  properties: { value: 'neo4j/${neo4jPassword}' }
}

resource neo4jPasswordSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: vault
  name: 'neo4j-password'
  properties: { value: neo4jPassword }
}

resource langfuseSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = if (tracing) {
  parent: vault
  name: 'langfuse-secret-key'
  properties: { value: langfuseSecretKey }
}

resource openAi 'Microsoft.CognitiveServices/accounts@2024-10-01' existing = {
  name: openAiAccountName
}

resource pullRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(registry.id, identity.id, roles.acrPull)
  scope: registry
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.acrPull)
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource secretsRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(vault.id, identity.id, roles.keyVaultSecretsUser)
  scope: vault
  properties: {
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      roles.keyVaultSecretsUser
    )
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource openAiRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(openAi.id, identity.id, roles.openAiUser)
  scope: openAi
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.openAiUser)
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// The evaluation gate in GitHub Actions signs in as this identity with an OpenID Connect token:
// no secret is stored in GitHub. It may pull the data images and call the model, nothing else.
resource ciIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-maguta-ci'
  location: location
  tags: tags
}

// federated credentials on one identity must be created one after another
resource ciPullRequests 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = {
  parent: ciIdentity
  name: 'github-pull-requests'
  properties: {
    issuer: 'https://token.actions.githubusercontent.com'
    subject: '${githubSubject}:pull_request'
    audiences: ['api://AzureADTokenExchange']
  }
}

resource ciMain 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = {
  parent: ciIdentity
  name: 'github-main'
  dependsOn: [ciPullRequests]
  properties: {
    issuer: 'https://token.actions.githubusercontent.com'
    subject: '${githubSubject}:ref:refs/heads/main'
    audiences: ['api://AzureADTokenExchange']
  }
}

resource ciPullRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(registry.id, ciIdentity.id, roles.acrPull)
  scope: registry
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.acrPull)
    principalId: ciIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource ciOpenAiRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(openAi.id, ciIdentity.id, roles.openAiUser)
  scope: openAi
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.openAiUser)
    principalId: ciIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = if (ownEnvironment) {
  name: 'cae-maguta'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs!.properties.customerId
        sharedKey: logs!.listKeys().primarySharedKey
      }
    }
  }
}

var secrets = concat(
  [
    { name: 'neo4j-auth', keyVaultUrl: neo4jAuth.properties.secretUri, identity: identity.id }
    { name: 'neo4j-password', keyVaultUrl: neo4jPasswordSecret.properties.secretUri, identity: identity.id }
  ],
  tracing
    ? [{ name: 'langfuse-secret-key', keyVaultUrl: langfuseSecret!.properties.secretUri, identity: identity.id }]
    : []
)

var apiEnv = concat(
  [
    { name: 'MAGUTA_ENVIRONMENT', value: 'azure' }
    { name: 'MAGUTA_NEO4J_URI', value: 'bolt://localhost:7687' }
    { name: 'MAGUTA_NEO4J_PASSWORD', secretRef: 'neo4j-password' }
    { name: 'MAGUTA_QDRANT_URL', value: 'http://localhost:6333' }
    { name: 'MAGUTA_AZURE_OPENAI_ENDPOINT', value: openAiEndpoint }
    { name: 'MAGUTA_AZURE_OPENAI_USE_IDENTITY', value: 'true' }
    { name: 'MAGUTA_AZURE_OPENAI_CHAT_DEPLOYMENT', value: chatDeployment }
    { name: 'MAGUTA_AZURE_OPENAI_EMBEDDING_DEPLOYMENT', value: embeddingDeployment }
    { name: 'MAGUTA_API_QUESTIONS_PER_DAY', value: string(questionsPerDay) }
    { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
  ],
  tracing
    ? [
        { name: 'LANGFUSE_PUBLIC_KEY', value: langfusePublicKey }
        { name: 'LANGFUSE_SECRET_KEY', secretRef: 'langfuse-secret-key' }
        { name: 'LANGFUSE_HOST', value: langfuseHost }
      ]
    : []
)

resource app 'Microsoft.App/containerApps@2024-03-01' = if (deployApp) {
  name: 'ca-maguta'
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identity.id}': {} }
  }
  dependsOn: [pullRole, secretsRole, openAiRole]
  properties: {
    managedEnvironmentId: ownEnvironment ? environment.id : existingEnvironmentId
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
      registries: [{ server: registry.properties.loginServer, identity: identity.id }]
      secrets: secrets
    }
    template: {
      containers: [
        {
          name: 'api'
          image: '${registry.properties.loginServer}/maguta-api:${imageTag}'
          resources: { cpu: json('0.75'), memory: '1.5Gi' }
          env: apiEnv
          probes: [
            {
              type: 'Liveness'
              httpGet: { path: '/healthz', port: 8000 }
              periodSeconds: 30
            }
            {
              type: 'Startup'
              httpGet: { path: '/healthz', port: 8000 }
              periodSeconds: 5
              failureThreshold: 24
            }
          ]
        }
        {
          name: 'neo4j'
          image: '${registry.properties.loginServer}/maguta-neo4j:${imageTag}'
          resources: { cpu: json('0.75'), memory: '1.5Gi' }
          env: [
            { name: 'NEO4J_AUTH', secretRef: 'neo4j-auth' }
            { name: 'NEO4J_server_memory_heap_max__size', value: '512m' }
            { name: 'NEO4J_server_memory_pagecache_size', value: '128m' }
          ]
        }
        {
          name: 'qdrant'
          image: '${registry.properties.loginServer}/maguta-qdrant:${imageTag}'
          resources: { cpu: json('0.5'), memory: '1Gi' }
        }
      ]
      scale: {
        minReplicas: minReplicas
        maxReplicas: 1 // the rate limits are counted in memory, exact for one replica
        rules: [{ name: 'http', http: { metadata: { concurrentRequests: '20' } } }]
      }
    }
  }
}

output registryName string = registry.name
output registryServer string = registry.properties.loginServer
output url string = deployApp ? 'https://${app!.properties.configuration.ingress.fqdn}' : ''
output identityClientId string = identity.properties.clientId
output ciClientId string = ciIdentity.properties.clientId
