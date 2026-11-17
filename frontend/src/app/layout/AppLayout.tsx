// The app shell around every logged-in page (requirements 14.3): dark sidebar on the left, white header
// across the top, light content area below it where the current page (<Outlet/>) appears.
import { Layout } from "antd";
import { useState } from "react";
import { Outlet, useLocation } from "react-router";

import { findPage } from "../navigation";
import { AppHeader } from "./AppHeader";
import { Sidebar } from "./Sidebar";

export function AppLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const location = useLocation();
  const page = findPage(location.pathname);

  return (
    <Layout style={{ minHeight: "100vh" }}>
      <Layout.Sider
        collapsible
        collapsed={collapsed}
        trigger={null}
        width={232}
        collapsedWidth={64}
        style={{ position: "sticky", top: 0, height: "100vh" }}
      >
        <Sidebar activePage={page} collapsed={collapsed} />
      </Layout.Sider>
      <Layout>
        <AppHeader
          sidebarCollapsed={collapsed}
          onToggleSidebar={() => setCollapsed((value) => !value)}
        />
        <Layout.Content style={{ padding: 24 }}>
          <Outlet />
        </Layout.Content>
      </Layout>
    </Layout>
  );
}
