// What the rider app shows of an item right now (FR-APP-01): Showing, Scheduled (ON, its
// window not started), Ended (ON, its window over) or OFF; always a word, never colour alone.
import type { ContentItem } from "../../api/types";
import { StatusChip } from "../../components/list/StatusChip";
import { useT } from "../../i18n/useT";
import { visibility, VISIBILITY_TONE } from "./orderedContent";

export function VisibilityChip({
  item,
  now,
}: {
  item: Pick<ContentItem, "status" | "publish_from" | "publish_to">;
  now?: Date;
}) {
  const { t } = useT();
  const state = visibility(item, now);
  return <StatusChip tone={VISIBILITY_TONE[state]}>{t(`content:visibility.${state}`)}</StatusChip>;
}
