import { Activity, BellRing, BrickWall, Cog, Database, KeyRound, LockKeyhole, Boxes, Globe, Rocket, Cpu, FileText, FolderTree, ScrollText, SquareTerminal, UserCog, Users } from "lucide-react";

export const NAVIGATION = [
  {
    group: "Compute & Telemetry",
    items: [
      { to: "/", label: "Overview", icon: Activity, permission: "metrics:read" },
      { to: "/services", label: "Services and cron", icon: Cog, permission: "host:read" },
      { to: "/processes", label: "Processes", icon: Cpu, permission: "processes:read" },
      { to: "/files", label: "Files", icon: FolderTree, permission: "files:read" },
      { to: "/terminal", label: "Terminal", icon: SquareTerminal, permission: "terminal:use" },
      { to: "/logs", label: "Logs", icon: FileText, permission: "logs:read" },
    ],
  },
  {
    group: "Web & Networking",
    items: [{ to: "/sites", label: "Sites and SSL", icon: Globe, permission: "web:read" },
      { to: "/firewall", label: "Firewall", icon: BrickWall, permission: "host:read" }],
  },
  {
    group: "Code & Processes",
    items: [
      { to: "/apps", label: "Applications", icon: Boxes, permission: "apps:read" },
      { to: "/deployments", label: "Deployments", icon: Rocket, permission: "apps:read" },
      { to: "/databases", label: "Databases", icon: Database, permission: "host:read" },
    ],
  },
  {
    group: "Security & Governance",
    items: [
      { to: "/users", label: "Users and roles", icon: Users, permission: "users:read" },
      { to: "/ssh", label: "SSH access", icon: KeyRound, permission: "ssh:read" },
      { to: "/secrets", label: "Secrets", icon: LockKeyhole, permission: "secrets:read" },
      { to: "/alerts", label: "Alerts", icon: BellRing, permission: "alerts:read" },
      { to: "/audit", label: "Audit log", icon: ScrollText, permission: "audit:read" },
      { to: "/account", label: "My account", icon: UserCog, permission: "account:self" },
    ],
  },
];
