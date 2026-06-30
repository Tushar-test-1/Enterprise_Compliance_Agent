import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");

  process.env.VITE_ENTRA_SPA_CLIENT_ID =
    env.ENTRA_SPA_CLIENT_ID || env.VITE_ENTRA_SPA_CLIENT_ID;
  process.env.VITE_ENTRA_TENANT_ID =
    env.ENTRA_TENANT_ID || env.VITE_ENTRA_TENANT_ID;

  return {
    plugins: [react()],
    build: {
      rollupOptions: {
        output: {
          manualChunks: {
            auth: ["@azure/msal-browser", "@azure/msal-react"],
            motion: ["framer-motion"],
            icons: ["lucide-react"]
          }
        }
      }
    },
    server: {
      port: 5173,
      proxy: {
        "/api": {
          target: "http://localhost:8080",
          changeOrigin: true,
          secure: false
        }
      }
    }
  };
});
