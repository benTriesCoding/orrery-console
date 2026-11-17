// "Loading…" with a spinner (FR-SHELL-08). fullPage centres it in the whole window.
import { Flex, Spin, Typography } from "antd";

import { useT } from "../../i18n/useT";

export function LoadingState({ fullPage = false }: { fullPage?: boolean }) {
  const { t } = useT();
  return (
    <Flex
      vertical
      align="center"
      justify="center"
      gap={12}
      role="status"
      aria-live="polite"
      style={{ minHeight: fullPage ? "100vh" : 160, padding: 24 }}
    >
      <Spin size="large" />
      <Typography.Text type="secondary">{t("common:state.loading")}</Typography.Text>
    </Flex>
  );
}
