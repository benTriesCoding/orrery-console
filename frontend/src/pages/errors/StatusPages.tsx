// The 403 and 404 pages (FR-SHELL-06), shown inside the app shell with a way back home.
// 403: the user's role lacks the page's permission. 404: no page has this address.
// Simple icons in the brand colour, like the placeholders, instead of large illustrations.
import { CompassOutlined, LockOutlined } from "@ant-design/icons";
import { Button, Card, Result } from "antd";
import type { ReactNode } from "react";
import { useNavigate } from "react-router";

import { useDocumentTitle } from "../../app/layout/useDocumentTitle";
import { useT } from "../../i18n/useT";

interface StatusPageProps {
  icon: ReactNode;
  title: string;
  description: string;
}

function StatusPage({ icon, title, description }: StatusPageProps) {
  const { t } = useT();
  const navigate = useNavigate();
  useDocumentTitle(title);

  return (
    <Card>
      <Result
        icon={icon}
        title={title}
        subTitle={description}
        extra={
          <Button type="primary" onClick={() => void navigate("/")}>
            {t("shell:errorPage.backHome")}
          </Button>
        }
      />
    </Card>
  );
}

export function ForbiddenPage() {
  const { t } = useT();
  return (
    <StatusPage
      icon={<LockOutlined />}
      title={t("shell:errorPage.forbiddenTitle")}
      description={t("shell:errorPage.forbiddenDescription")}
    />
  );
}

export function NotFoundPage() {
  const { t } = useT();
  return (
    <StatusPage
      icon={<CompassOutlined />}
      title={t("shell:errorPage.notFoundTitle")}
      description={t("shell:errorPage.notFoundDescription")}
    />
  );
}
