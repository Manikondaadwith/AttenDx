import { useEffect, useRef, useState } from "react";
import { Activity, BookOpen, ChevronDown, CircleHelp, ClipboardList, FileClock, Home, LogOut, Menu, PanelLeftClose, Settings } from "lucide-react";

const groups = [
  ["Workspace", [["Overview", Home], ["Multimodal analysis", Activity], ["Cognitive assessment", ClipboardList], ["Analysis History", FileClock]]],
  ["Resources", [["Research Brief", BookOpen], ["Help & guidance", CircleHelp]]],
];
export const pageLabel = page => ({ "Analysis History": "Analysis history", "Research Brief": "Research brief", "Analysis": "Analysis report", "Analysis progress": "Report preparation", "Consent": "Assessment information and consent", "Tasks": "Cognitive assessment" })[page] || page;

export function WorkspaceSidebar({ page, go, onIntent, open, collapsed }) {
  return <aside id="attendx-main-menu" className={`attendx-nav ${open ? "attendx-nav-open" : ""}`}>
    <button type="button" className="attendx-nav-brand" onClick={()=>go("Overview")} aria-label="AttenDx Overview" title={collapsed ? "AttenDx Overview" : undefined}>
      <img src="/assets/attendx-logo-symbol.png" alt=""/><span>AttenDx</span>
    </button>
    {groups.map(([label, items])=><nav key={label} aria-label={label}><p>{label}</p>{items.map(([key, Icon])=>
      <button type="button" key={key} aria-current={page===key ? "page" : undefined} aria-label={pageLabel(key)}
        title={collapsed ? pageLabel(key) : undefined} onFocus={()=>onIntent?.(key)}
        onPointerEnter={()=>onIntent?.(key)} onClick={()=>go(key)}><Icon size={18} aria-hidden="true"/><span>{pageLabel(key)}</span></button>
    )}</nav>)}
    <p className="attendx-nav-footer">Research use only</p>
  </aside>;
}

export function WorkspaceTopbar({ page, name, toggle, expanded, onSettings, onSignOut }) {
  const [open, setOpen] = useState(false);
  const account = useRef(null);
  const trigger = useRef(null);
  const displayName = (name?.trim() || "AttenDx").replace(/(^|\s)(\p{L})/gu, (_, space, letter) => space + letter.toLocaleUpperCase());
  const initials = displayName.split(/\s+/u).slice(0,2).map(word=>Array.from(word)[0]).join("");
  useEffect(()=>{setOpen(false);},[page]);
  useEffect(()=>{
    if (!open) return;
    const close = event => { if (!account.current?.contains(event.target)) setOpen(false); };
    const focusOutside = event => {if (!account.current?.contains(event.target)) setOpen(false);};
    const escape = event => { if (event.key === "Escape") {setOpen(false); trigger.current?.focus();} };
    document.addEventListener("pointerdown",close);
    document.addEventListener("keydown",escape);
    document.addEventListener("focusin",focusOutside);
    return ()=>{document.removeEventListener("pointerdown",close); document.removeEventListener("keydown",escape);document.removeEventListener("focusin",focusOutside);};
  },[open]);
  return <header className="ad-topbar">
    <button className="ad-menu-toggle" type="button" onClick={toggle} aria-label="Toggle navigation" aria-controls="attendx-main-menu" aria-expanded={expanded}>{expanded ? <PanelLeftClose size={19}/> : <Menu size={19}/>}</button>
    <p>{pageLabel(page)}</p>
    <div className="ad-account" ref={account}>
      <button ref={trigger} type="button" className="ad-account-trigger" aria-label="Account menu" aria-expanded={open} aria-controls="workspace-account-popover" onClick={()=>setOpen(value=>!value)}><span className="ad-account-avatar">{initials}</span><ChevronDown size={15}/></button>
      <div className="ad-account-popover" id="workspace-account-popover" data-open={open} aria-hidden={!open}>
        <div className="ad-account-profile">
          <span className="ad-account-avatar" aria-hidden="true">{initials}</span>
          <div><strong>{displayName}</strong><small>Personal workspace</small></div>
        </div>
        <button type="button" tabIndex={open ? 0 : -1} onClick={()=>{setOpen(false);onSettings();}}><Settings size={17}/> Account settings</button>
        <button type="button" tabIndex={open ? 0 : -1} className="ad-account-signout" onClick={onSignOut}><LogOut size={17}/> Sign out</button>
      </div>
    </div>
  </header>;
}
