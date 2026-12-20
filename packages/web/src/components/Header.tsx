import { LogOut } from "lucide-react";
import { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { logout } from "../api";

export default function Header({ children }: { children?: ReactNode }) {
  const navigate = useNavigate();
  return (
    <header className="flex h-14 shrink-0 items-center gap-3 border-b border-ink px-4 sm:gap-4 sm:px-5">
      <Link to="/" className="flex items-center gap-2.5">
        <span className="block h-3.5 w-3.5 bg-signal" />
        <span className="hidden text-sm font-semibold sm:inline">Audit Assistant</span>
      </Link>
      <div className="flex min-w-0 flex-1 items-center gap-3">{children}</div>
      <button
        onClick={() => {
          logout();
          navigate("/login");
        }}
        className="flex items-center gap-1.5 text-sm hover:text-signal"
      >
        <LogOut className="h-4 w-4" /> <span className="hidden sm:inline">Sign out</span>
      </button>
    </header>
  );
}
