// Left sidebar (FR-SHELL-01): the Appendix A modules the user may see, multi-page modules as
// expandable groups, the current page highlighted. Collapsing to icons is controlled by
// AppLayout (button in the header).
//
// The footer switches between All (every module) and Favorites (FR-SHELL-02): the pages the
// user starred beside a page title, as one flat list in the order they were starred. The
// collapsed sidebar always shows All, as icons.
import {
  AppstoreOutlined,
  BarChartOutlined,
  CarOutlined,
  CustomerServiceOutlined,
  DashboardOutlined,
  EnvironmentOutlined,
  MobileOutlined,
  ScheduleOutlined,
  SettingOutlined,
  StarOutlined,
  TeamOutlined,
  UserOutlined,
} from "@ant-design/icons";
import { Flex, Menu, type MenuProps, Segmented, Typography } from "antd";
import { type ReactNode, useState } from "react";
import { useNavigate } from "react-router";

import "./sidebar.css";

import { useCurrentUser } from "../../auth/authContext";
import { useT } from "../../i18n/useT";
import { useFavoritePages } from "../favorites";
import { type ModuleKey, type PageEntry, visibleModules } from "../navigation";

type MenuItem = Required<MenuProps>["items"][number];
type SidebarView = "all" | "favorites";

const MODULE_ICONS: Record<ModuleKey, ReactNode> = {
  home: <DashboardOutlined />,
  operations: <ScheduleOutlined />,
  fleet: <CarOutlined />,
  appContent: <MobileOutlined />,
  map: <EnvironmentOutlined />,
  customerCenter: <CustomerServiceOutlined />,
  accounts: <TeamOutlined />,
  passengers: <UserOutlined />,
  statistics: <BarChartOutlined />,
  administration: <SettingOutlined />,
};

interface SidebarProps {
  activePage: PageEntry | undefined;
  collapsed: boolean;
}

export function Sidebar({ activePage, collapsed }: SidebarProps) {
  const { t } = useT();
  const user = useCurrentUser();
  const navigate = useNavigate();
  const favorites = useFavoritePages();
  const [view, setView] = useState<SidebarView>("all");
  const showFavorites = view === "favorites" && !collapsed;

  const allItems: MenuItem[] = visibleModules(user.permissions).map((module) => {
    const [onlyPage] = module.pages;
    if (module.pages.length === 1 && onlyPage) {
      // A module with one page is a single entry, labelled with the module name.
      return {
        key: onlyPage.path,
        icon: MODULE_ICONS[module.key],
        label: t(`shell:module.${module.key}`),
      };
    }
    return {
      key: module.key,
      icon: MODULE_ICONS[module.key],
      label: t(`shell:module.${module.key}`),
      children: module.pages.map((page) => ({
        key: page.path,
        label: t(`shell:page.${page.key}`),
      })),
    };
  });

  const favoriteItems: MenuItem[] = favorites.pages.map((page) => ({
    key: page.path,
    icon: MODULE_ICONS[page.module.key],
    label: t(`shell:page.${page.key}`),
  }));

  return (
    <Flex vertical className="orrery-sidebar" style={{ height: "100%" }}>
      <div style={{ flex: 1, minHeight: 0, overflowY: "auto" }}>
        {showFavorites && favoriteItems.length === 0 ? (
          <Typography.Paragraph
            style={{ color: "rgb(255 255 255 / 65%)", padding: "16px 20px", margin: 0 }}
          >
            {t("shell:sidebar.noFavorites")}
          </Typography.Paragraph>
        ) : (
          <Menu
            key={showFavorites ? "favorites" : "all"}
            theme="dark"
            mode="inline"
            aria-label={t(showFavorites ? "shell:sidebar.favorites" : "shell:sidebar.all")}
            items={showFavorites ? favoriteItems : allItems}
            selectedKeys={activePage ? [activePage.path] : []}
            defaultOpenKeys={activePage && !showFavorites ? [activePage.module.key] : []}
            onClick={({ key }) => void navigate(key)}
            style={{ borderInlineEnd: 0, paddingTop: 8 }}
          />
        )}
      </div>
      {!collapsed && (
        <div style={{ padding: 12, borderTop: "1px solid rgb(255 255 255 / 12%)" }}>
          <Segmented<SidebarView>
            block
            size="small"
            value={view}
            onChange={setView}
            aria-label={t("shell:sidebar.view")}
            options={[
              { value: "all", label: t("shell:sidebar.all"), icon: <AppstoreOutlined /> },
              {
                value: "favorites",
                label: t("shell:sidebar.favorites"),
                icon: <StarOutlined />,
              },
            ]}
          />
        </div>
      )}
    </Flex>
  );
}
