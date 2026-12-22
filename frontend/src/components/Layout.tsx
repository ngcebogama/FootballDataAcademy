import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";

const NAV = [
  { to: "/", label: "Programme overview", hint: "Progress, weeks and competencies", end: true },
  { to: "/curriculum", label: "Curriculum", hint: "All modules and lessons" },
  { to: "/assessment", label: "Knowledge checks", hint: "Test your understanding" },
  { to: "/projects", label: "Practical projects", hint: "Build SFD assets" },
  { to: "/datasets", label: "Data playground", hint: "Preview football datasets" },
  { to: "/notebook", label: "Learning notebook", hint: "Record your work" },
];

export default function Layout() {
  const { user, logout, hasPermission } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="shell">
      <header className="top">
        <div className="brand">
          <div className="logo">SFD</div>
          <div>
            <div className="eyebrow">Football Intelligence &amp; Development</div>
            <h1>FOOTBALL DATA ACADEMY</h1>
          </div>
        </div>
        <div className="top-right">
          <span className="pill">{user?.roles.join(", ") ?? ""}</span>
          <span className="pill">{user?.full_name || user?.email}</span>
          <button className="btn" onClick={handleLogout}>
            Sign out
          </button>
        </div>
      </header>
      <div className="layout">
        <aside className="sidebar">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => `navbtn${isActive ? " active" : ""}`}
            >
              {item.label}
              <small>{item.hint}</small>
            </NavLink>
          ))}
          {hasPermission("curriculum:write") && (
            <NavLink
              to="/admin"
              className={({ isActive }) => `navbtn${isActive ? " active" : ""}`}
            >
              Administration
              <small>Users, curriculum, audit, AI cost</small>
            </NavLink>
          )}
        </aside>
        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
