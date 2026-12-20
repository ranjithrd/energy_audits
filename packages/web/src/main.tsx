import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { isLoggedIn } from "./api";
import AuditPage from "./pages/AuditPage";
import Home from "./pages/Home";
import Login from "./pages/Login";
import "./index.css";

function Private({ children }: { children: React.ReactElement }) {
  return isLoggedIn() ? children : <Navigate to="/login" replace />;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/" element={<Private><Home /></Private>} />
        <Route path="/audits/:id" element={<Private><AuditPage /></Private>} />
      </Routes>
    </BrowserRouter>
  </React.StrictMode>,
);
