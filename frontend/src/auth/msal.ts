import { PublicClientApplication } from "@azure/msal-browser";

const clientId = import.meta.env.VITE_ENTRA_SPA_CLIENT_ID;
const tenantId = import.meta.env.VITE_ENTRA_TENANT_ID;

if (!clientId || !tenantId) {
  throw new Error("Missing VITE_ENTRA_SPA_CLIENT_ID or VITE_ENTRA_TENANT_ID.");
}

export const loginRequest = {
  scopes: [`api://${clientId}/Chat.ReadWrite`]
};

// Helper to ensure initialization in callers that may import the instance directly
export async function ensureMsalInitialized() {
  // initialize is idempotent; safe to call multiple times
  // consumers (e.g., tests) can await this before using the instance
  await msalInstance.initialize();
  return msalInstance;
}

export const msalInstance = new PublicClientApplication({
  auth: {
    clientId,
    authority: `https://login.microsoftonline.com/${tenantId}`,
    redirectUri: window.location.origin
  },
  cache: {
    cacheLocation: "localStorage"
  }
});

