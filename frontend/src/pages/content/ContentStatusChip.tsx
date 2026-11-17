// An app content item's status as a labelled chip: ON (shown in the rider app) or OFF.
import type { ContentStatus } from "../../api/types";
import { StatusChip } from "../../components/list/StatusChip";
import { useT } from "../../i18n/useT";
import { CONTENT_TONE } from "./articleForm";

export function ContentStatusChip({ status }: { status: ContentStatus }) {
  const { t } = useT();
  return <StatusChip tone={CONTENT_TONE[status]}>{t(`content:status.${status}`)}</StatusChip>;
}
