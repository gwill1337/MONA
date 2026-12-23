import { useState } from "react";
import { Activity, BookOpenText, ChevronDown, FileText, LayoutDashboard, Menu, Puzzle, Shield, Terminal, Users } from "lucide-react";
import { Link, NavLink, useMatch } from "react-router-dom";

const navItems = [
    { label: "Admin panel", path: "/", icon: Shield },
    { label: "Dashboard", path: "/dashboard", icon: LayoutDashboard },
    { label: "Userboard", path: "/userboard", icon: Users },
    { label: "MCP Server", path: "/mcp", icon: Terminal },
    { label: "Integrations", path: "/integrations", icon: Puzzle },
    { label: "Documentation", path: "/docs", icon: BookOpenText },
];

export function Sidebar() {
    const [menuOpen, setMenuOpen] = useState(false);
    const integrationsOpen = !!useMatch("/integrations/*");
    const items = navItems.flatMap(item => item.path === "/integrations" && integrationsOpen
        ? [item, { label: "Agent Reports", path: "/integrations/reports", icon: FileText }]
        : [item]);
    const closeMenu = () => setMenuOpen(false);

    return (
        <aside className="z-10 flex max-h-dvh w-full shrink-0 flex-col border-b border-white/10 bg-[#0F0E0E] md:w-72 md:gap-8 md:border-r md:border-b-0 md:px-3 md:py-6">
            <div className="flex min-h-16 shrink-0 items-center justify-between bg-neutral-950 px-5 md:min-h-0 md:bg-transparent md:px-2">
                <Link to="/" onClick={closeMenu} className="inline-flex items-center gap-2 hover:opacity-90">
                    <Activity size={30} />
                    <span className="font-syne text-xl font-bold">MONA</span>
                </Link>
                <button
                    type="button"
                    aria-label={menuOpen ? "Close navigation" : "Open navigation"}
                    aria-expanded={menuOpen}
                    aria-controls="main-navigation"
                    onClick={() => setMenuOpen(open => !open)}
                    className="grid size-11 place-items-center rounded-sm text-gray-300 hover:bg-white/10 md:hidden"
                >
                    <Menu size={20} />
                </button>
            </div>
            <nav
                id="main-navigation"
                aria-label="Main navigation"
                className={`${menuOpen ? "flex" : "hidden"} flex-col gap-2 overflow-y-auto px-3 pb-3 md:flex md:p-0`}
            >
                {items.map(({ label, path, icon: Icon }) => (
                    <NavLink
                        key={path}
                        to={path}
                        end
                        onClick={path === "/integrations" && !integrationsOpen ? undefined : closeMenu}
                        className={({ isActive }) =>
                            `flex min-h-11 shrink-0 items-center gap-2 rounded-sm pr-3 py-2 font-semibold ${path === "/integrations/reports" ? "pl-10 text-base" : "pl-3 md:text-lg"} ${isActive
                                ? "bg-gray-400/10 text-white"
                                : "text-gray-400 hover:bg-gray-400/10"
                            }`
                        }
                    >
                        <Icon size={18} />
                        {label}
                        {path === "/integrations" && <ChevronDown size={16} className={`ml-auto ${integrationsOpen ? "" : "-rotate-90"}`} />}
                    </NavLink>
                ))}
            </nav>
        </aside>
    );
}
