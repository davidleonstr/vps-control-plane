import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { ToastContainer } from "react-toastify";
import "react-toastify/dist/ReactToastify.css";
import App from "./app/App.jsx";
import { AuthProvider } from "./features/auth/AuthContext.jsx";
import { useIsMobile } from "./hooks/useMediaQuery.js";
import { ThemeProvider, useTheme } from "./hooks/useTheme.jsx";
import "./index.css";

function Toasts() {
  const { theme } = useTheme();
  const mobile = useIsMobile();
  return <ToastContainer position={mobile ? "top-center" : "bottom-right"} theme={theme} autoClose={mobile ? 2500 : 4000} hideProgressBar newestOnTop />;
}

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ThemeProvider>
      <BrowserRouter>
        <AuthProvider>
          <App />
        </AuthProvider>
      </BrowserRouter>
      <Toasts />
    </ThemeProvider>
  </React.StrictMode>,
);
