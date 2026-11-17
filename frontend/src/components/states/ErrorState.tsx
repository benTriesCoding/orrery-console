// A failed load with a translated reason and a Retry button (FR-SHELL-08, NFR-REL-02).
// The message comes from the error's kind (errors:kind.*), never from the server's English
// text; the request ID is shown so a bug report can be traced in the backend logs.
import { Button, Flex, Result } from "antd";

import { isApiError } from "../../api/problem";
import { useT } from "../../i18n/useT";

interface ErrorStateProps {
  error: unknown;
  onRetry?: () => void;
  fullPage?: boolean;
}

export function ErrorState({ error, onRetry, fullPage = false }: ErrorStateProps) {
  const { t } = useT();
  const kind = isApiError(error) ? error.kind : "http";
  const requestId = isApiError(error) ? error.requestId : null;

  return (
    <Flex align="center" justify="center" style={{ minHeight: fullPage ? "100vh" : 160 }}>
      <Result
        status="warning"
        title={t(`errors:kind.${kind}`)}
        subTitle={requestId ? t("errors:requestId", { id: requestId }) : undefined}
        extra={
          onRetry ? (
            <Button type="primary" onClick={onRetry}>
              {t("common:action.retry")}
            </Button>
          ) : undefined
        }
      />
    </Flex>
  );
}
