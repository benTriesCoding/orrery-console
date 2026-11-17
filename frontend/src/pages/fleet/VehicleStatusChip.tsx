// A vehicle's status as a labelled chip: Active, Maintenance or Inactive.
import type { VehicleStatus } from "../../api/types";
import { StatusChip } from "../../components/list/StatusChip";
import { useT } from "../../i18n/useT";
import { STATUS_TONE } from "./vehicleForm";

export function VehicleStatusChip({ status }: { status: VehicleStatus }) {
  const { t } = useT();
  return <StatusChip tone={STATUS_TONE[status]}>{t(`fleet:status.${status}`)}</StatusChip>;
}
