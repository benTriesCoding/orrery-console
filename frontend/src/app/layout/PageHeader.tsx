// Breadcrumbs and title above every page (FR-SHELL-05), taken from the navigation table, so
// no page has to set them itself. Breadcrumbs: home icon / module (if it has several pages) /
// page. The browser tab shows "Page · Brand". The star beside the title adds the page to the
// sidebar's Favorites (FR-SHELL-02).
import { HomeOutlined } from "@ant-design/icons";
import { Breadcrumb, Flex, Typography } from "antd";
import { Link } from "react-router";

import { useT } from "../../i18n/useT";
import type { PageEntry } from "../navigation";
import { FavoriteButton } from "./FavoriteButton";
import { useDocumentTitle } from "./useDocumentTitle";

export function PageHeader({ page }: { page: PageEntry }) {
  const { t } = useT();
  const title = t(`shell:page.${page.key}`);
  useDocumentTitle(title);

  const items = [
    {
      title: (
        <Link to="/" aria-label={t("shell:module.home")}>
          <HomeOutlined />
        </Link>
      ),
    },
    ...(page.module.pages.length > 1 ? [{ title: t(`shell:module.${page.module.key}`) }] : []),
    { title },
  ];

  return (
    <div style={{ marginBottom: 16 }}>
      <Breadcrumb items={items} />
      <Flex align="center" gap={4} style={{ marginTop: 8 }}>
        <Typography.Title level={4} style={{ margin: 0 }}>
          {title}
        </Typography.Title>
        <FavoriteButton pageKey={page.key} />
      </Flex>
    </div>
  );
}
