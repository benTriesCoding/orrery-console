// A call's status as a labelled chip (requirements 14.3), used by the Calls page and the passenger
// detail; the colour only supports the text (NFR-USE-02).
import type { CallStatus } from "../../api/types";
import { StatusChip } from "../../components/list/StatusChip";
import { useT } from "../../i18n/useT";
import { CALL_TONE } from "./callText";

export function CallStatusChip({ status }: { status: CallStatus }) {
  const { t } = useT();
  return <StatusChip tone={CALL_TONE[status]}>{t(`support:call.status.${status}`)}</StatusChip>;
}
