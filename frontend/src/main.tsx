import React from "react";
import ReactDOM from "react-dom/client";
import { MsalProvider } from "@azure/msal-react";
import App from "./App";
import { msalInstance } from "./auth/msal";
import "./index.css";

const root = ReactDOM.createRoot(document.getElementById("root")!);

async function bootstrap() {
  try {
    await msalInstance.initialize();

    const redirectResult = await msalInstance.handleRedirectPromise();
    if (redirectResult?.account) {
      msalInstance.setActiveAccount(redirectResult.account);
    }

    // If no active account but there is exactly one cached, set it.
    if (!msalInstance.getActiveAccount()) {
      const accounts = msalInstance.getAllAccounts();
      if (accounts.length === 1) {
        msalInstance.setActiveAccount(accounts[0]);
      }
    }

    root.render(
      <React.StrictMode>
        <MsalProvider instance={msalInstance}>
          <App />
        </MsalProvider>
      </React.StrictMode>
    );
  } catch (error) {
    console.error("MSAL initialization failed", error);
    root.render(
      <div style={{ padding: "1rem", color: "white", background: "#1f2937", fontFamily: "Inter, sans-serif" }}>
        <h2>Authentication failed to initialize.</h2>
        <pre>{String((error as Error)?.message ?? error)}</pre>
      </div>
    );
  }
}

void bootstrap();

