// Header across the top (FR-SHELL-03): sidebar toggle and brand on the left; region switcher,
// language switcher and user menu (name, role, change password, log out) on the right. Region
// and language are saved to the user's account (PATCH /auth/me/preferences, FR-SHELL-04).
import {
  EnvironmentOutlined,
  KeyOutlined,
  LogoutOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  UserOutlined,
} from "@ant-design/icons";
import {
  App as AntApp,
  Button,
  Dropdown,
  Flex,
  Layout,
  type MenuProps,
  Select,
  theme,
  Typography,
} from "antd";
import { useState } from "react";

import { isApiError } from "../../api/problem";
import { useUpdatePreferences } from "../../api/queries";
import { useAuth, useCurrentUser } from "../../auth/authContext";
import { ChangePasswordDialog } from "../../auth/ChangePasswordForm";
import { BrandMark } from "../../components/BrandMark";
import { LanguageSwitcher } from "../../components/LanguageSwitcher";
import { applyLocale } from "../../i18n";
import { localizedText } from "../../i18n/localized";
import type { Locale } from "../../i18n/resources";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";

/** Shows a failed save as a short translated message at the top of the screen. */
function useErrorMessage() {
  const { message } = AntApp.useApp();
  const { t } = useT();
  return (error: unknown) => {
    void message.error(t(`errors:kind.${isApiError(error) ? error.kind : "http"}`));
  };
}

function RegionSwitcher() {
  const { t, i18n } = useT();
  const { regions, region, selectRegion, switching } = useRegion();
  const showError = useErrorMessage();

  return (
    <Flex align="center" gap={6}>
      <EnvironmentOutlined aria-hidden />
      <Select
        aria-label={t("shell:header.region")}
        style={{ minWidth: 180 }}
        value={region?.id}
        placeholder={t("shell:header.noRegion")}
        loading={switching}
        disabled={switching || regions.length === 0}
        options={regions.map((item) => ({
          value: item.id,
          label: localizedText(item.name, i18n.language, item.default_locale),
        }))}
        onChange={(regionId: string) => {
          selectRegion(regionId).catch(showError);
        }}
      />
    </Flex>
  );
}

function HeaderLanguageSwitcher() {
  const { acceptSession } = useAuth();
  const updatePreferences = useUpdatePreferences();
  const showError = useErrorMessage();

  function changeLanguage(locale: Locale) {
    applyLocale(locale); // switch at once; the account is updated in the background
    updatePreferences.mutate({ locale }, { onSuccess: acceptSession, onError: showError });
  }

  return <LanguageSwitcher onChange={changeLanguage} />;
}

function UserMenu() {
  const { t } = useT();
  const user = useCurrentUser();
  const { logout } = useAuth();
  const [changing, setChanging] = useState(false);

  const items: MenuProps["items"] = [
    {
      type: "group",
      key: "who",
      label: (
        <Flex vertical>
          <Typography.Text strong>{user.display_name}</Typography.Text>
          <Typography.Text type="secondary">{t(`shell:role.${user.role}`)}</Typography.Text>
        </Flex>
      ),
    },
    { type: "divider" },
    {
      key: "password",
      icon: <KeyOutlined />,
      label: t("shell:header.changePassword"),
      onClick: () => setChanging(true),
    },
    {
      key: "logout",
      icon: <LogoutOutlined />,
      label: t("shell:header.logout"),
      onClick: () => void logout(),
    },
  ];

  return (
    <>
      <Dropdown menu={{ items }} trigger={["click"]} placement="bottomRight">
        <Button type="text" icon={<UserOutlined />}>
          {user.display_name}
        </Button>
      </Dropdown>
      <ChangePasswordDialog open={changing} onClose={() => setChanging(false)} />
    </>
  );
}

interface AppHeaderProps {
  sidebarCollapsed: boolean;
  onToggleSidebar: () => void;
}

export function AppHeader({ sidebarCollapsed, onToggleSidebar }: AppHeaderProps) {
  const { t } = useT();
  const { token } = theme.useToken();

  return (
    <Layout.Header
      style={{
        display: "flex",
        alignItems: "center",
        gap: 16,
        lineHeight: "normal",
        position: "sticky",
        top: 0,
        zIndex: 10,
        borderBottom: `1px solid ${token.colorBorderSecondary}`,
      }}
    >
      <Button
        type="text"
        icon={sidebarCollapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
        aria-label={t(sidebarCollapsed ? "shell:sidebar.expand" : "shell:sidebar.collapse")}
        onClick={onToggleSidebar}
      />
      <BrandMark />
      <div style={{ flex: 1 }} />
      <RegionSwitcher />
      <HeaderLanguageSwitcher />
      <UserMenu />
    </Layout.Header>
  );
}
