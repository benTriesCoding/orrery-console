// Bulk actions on the checked items of a content list (FR-LIST-08: delete, status toggle):
// Turn ON and Turn OFF (app_content.edit) and Delete (app_content.delete), each after a
// confirmation. All or nothing on the server: if one item cannot be changed (an item ON
// without the image it needs), none is, and the message says why. Home content and popups
// reach the rider app with the next Publish, notices at once.
import { CheckCircleOutlined, DeleteOutlined, StopOutlined } from "@ant-design/icons";
import { App as AntApp, Button } from "antd";

import { type BulkKind, useContentBulk } from "../../api/queries";
import type { BulkAction } from "../../api/types";
import { BulkBar } from "../../components/list/BulkBar";
import type { CheckedRows } from "../../components/list/useCheckedRows";
import { errorText } from "../../components/list/fieldErrors";
import { useT } from "../../i18n/useT";

interface ContentBulkBarProps {
  kind: BulkKind;
  regionId: string;
  checked: CheckedRows;
  canEdit: boolean;
  canDelete: boolean;
}

const DONE = { on: "doneOn", off: "doneOff", delete: "doneDelete" } as const;
const TITLE = { on: "onTitle", off: "offTitle", delete: "deleteTitle" } as const;

export function ContentBulkBar({
  kind,
  regionId,
  checked,
  canEdit,
  canDelete,
}: ContentBulkBarProps) {
  const { t } = useT();
  const { message, modal } = AntApp.useApp();
  const bulk = useContentBulk(kind, regionId);
  const count = checked.ids.length;
  const immediate = kind === "notice"; // the others wait for Publish

  const text = (action: BulkAction) => {
    if (action === "delete") {
      return t("content:bulk.deleteText");
    }
    const key = action === "on" ? "onText" : "offText";
    return t(`content:bulk.${key}${immediate ? "Notice" : ""}`);
  };

  const run = (action: BulkAction) => {
    const ids = checked.ids;
    modal.confirm({
      title: t(`content:bulk.${TITLE[action]}`, { count: ids.length }),
      content: text(action),
      okText: t(`content:bulk.${action}`),
      okButtonProps: { danger: action === "delete" },
      cancelText: t("list:form.cancel"),
      onOk: async () => {
        try {
          const result = await bulk.mutateAsync({ action, ids });
          void message.success(t(`content:bulk.${DONE[action]}`, { count: result.changed }));
          checked.clear();
        } catch (error) {
          void message.error(errorText(error, t));
        }
      },
    });
  };

  return (
    <BulkBar count={count} onClear={checked.clear}>
      {canEdit && (
        <>
          <Button size="small" icon={<CheckCircleOutlined />} onClick={() => run("on")}>
            {t("content:bulk.on")}
          </Button>
          <Button size="small" icon={<StopOutlined />} onClick={() => run("off")}>
            {t("content:bulk.off")}
          </Button>
        </>
      )}
      {canDelete && (
        <Button size="small" danger icon={<DeleteOutlined />} onClick={() => run("delete")}>
          {t("content:bulk.delete")}
        </Button>
      )}
    </BulkBar>
  );
}
