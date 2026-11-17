// The screen after signing in with a password an administrator set (a new account or a reset,
// FR-USER-02, D-135). Until the user chooses their own password the server refuses everything
// else (403 password-change-required), so the app shows only this screen, at whatever address
// was asked for; after the change the shell opens there. The user can also sign out.
import { Button, Card, Flex, theme, Typography } from "antd";

import { ChangePasswordForm } from "../../auth/ChangePasswordForm";
import { useAuth, useCurrentUser } from "../../auth/authContext";
import { BrandMark } from "../../components/BrandMark";
import { LanguageSwitcher } from "../../components/LanguageSwitcher";
import { useT } from "../../i18n/useT";

export function PasswordChangePage() {
  const { t } = useT();
  const { token } = theme.useToken();
  const { logout } = useAuth();
  const user = useCurrentUser();

  return (
    <Flex
      vertical
      align="center"
      justify="center"
      style={{ minHeight: "100vh", padding: 16, background: token.colorBgLayout }}
    >
      <Flex justify="flex-end" style={{ width: "100%", maxWidth: 400, marginBottom: 12 }}>
        <LanguageSwitcher />
      </Flex>
      <Card style={{ width: "100%", maxWidth: 400 }}>
        <Flex vertical align="center" gap={8} style={{ marginBottom: 16 }}>
          <BrandMark size={22} />
          <Typography.Title level={4} style={{ margin: 0 }}>
            {t("auth:password.title")}
          </Typography.Title>
          <Typography.Text type="secondary" style={{ textAlign: "center" }}>
            {t("auth:password.intro", { name: user.display_name })}
          </Typography.Text>
        </Flex>
        <ChangePasswordForm submitButton />
        <Button type="link" block style={{ marginTop: 8 }} onClick={() => void logout()}>
          {t("shell:header.logout")}
        </Button>
      </Card>
    </Flex>
  );
}
