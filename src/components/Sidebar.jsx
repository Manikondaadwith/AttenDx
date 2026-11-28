import { useState } from "react";
import { BookOpen, ChevronDown, ClipboardCheck, FileText, LayoutDashboard, LogOut, Settings, Users } from "lucide-react";


const menuItems = [
  { name: "Workspace", icon: LayoutDashboard },
  { name: "Participants", icon: Users },
  { name: "Behavioral Assessment", icon: ClipboardCheck },
  { name: "Analysis History", icon: FileText },
  { name: "Research Brief", icon: BookOpen },
];

export default function Sidebar({ page, setPage, onLogout, user, mobileOpen = false, collapsed = false }) {
  const [accountOpen, setAccountOpen] = useState(false);
  const displayName = user?.name || user?.email?.split("@")[0] || "Researcher";
  return <aside id="main-menu" className={`sidebar ${mobileOpen ? "mobile-open" : ""} ${collapsed ? "collapsed" : ""}`} aria-label="Main menu">
    <button className="brand brand-home" type="button" onClick={() => setPage("Workspace")} aria-label="AttenDx home" title={collapsed ? "Go to Workspace home" : undefined}><img className="brand-logo" src="/assets/attendx-logo-symbol.png" alt=""/><div><h2>AttenDx</h2><span>Research Platform</span></div></button>
    <p className="menu-label">WORKSPACE</p>
    <nav className="sidebar-menu">{menuItems.map((item) => {const Icon = item.icon;return <button key={item.name} className={`nav-item ${page === item.name ? "active" : ""}`} aria-current={page === item.name ? "page" : undefined} aria-label={item.name} title={collapsed ? item.name : undefined} onClick={() => setPage(item.name)}><Icon size={19}/><span>{item.name}</span></button>;})}</nav>
    <div className="sidebar-bottom"><div className="account-menu-wrap"><button className="account-menu-trigger" type="button" aria-expanded={accountOpen} onClick={() => setAccountOpen((value) => !value)} title={collapsed ? "Account menu" : undefined}><span className="avatar">{displayName.charAt(0).toUpperCase()}</span><span className="account-menu-label"><strong>{displayName}</strong></span><ChevronDown size={15}/></button>{accountOpen && <div className="account-menu-popover"><strong>{displayName}</strong><small>{user?.email}</small><button type="button" onClick={() => { setAccountOpen(false); setPage("Account settings"); }}><Settings size={16}/> Account settings</button><button type="button" onClick={() => {setAccountOpen(false);onLogout?.();}}><LogOut size={16}/> Log out</button></div>}</div></div>

  </aside>;
}
