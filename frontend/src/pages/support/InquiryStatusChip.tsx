// An inquiry's status as a labelled chip: waiting for an answer, or answered (FR-CS-04).
import type { InquiryStatus } from "../../api/types";
import { StatusChip } from "../../components/list/StatusChip";
import { useT } from "../../i18n/useT";
import { INQUIRY_TONE } from "./callText";

export function InquiryStatusChip({ status }: { status: InquiryStatus }) {
  const { t } = useT();
  return (
    <StatusChip tone={INQUIRY_TONE[status]}>{t(`support:inquiry.status.${status}`)}</StatusChip>
  );
}
